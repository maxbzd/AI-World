"""Independent processes, native R6 SQLite saves; no network or external accounts."""
import argparse
from collections import defaultdict
import concurrent.futures
import hashlib
import json
from pathlib import Path
import sqlite3
import statistics
import subprocess
import tempfile
import time

def run(bin,*args,ok=True):
    p=subprocess.run([str(bin),*map(str,args)],text=True,capture_output=True,timeout=120)
    if ok!=(p.returncode==0): raise AssertionError((args[0:2],p.returncode,p.stderr[-400:],p.stdout[-200:]))
    return p.stdout if ok else p.stderr

def snap(db):
    with sqlite3.connect(db) as cx:
        ev=list(cx.execute("SELECT * FROM events ORDER BY seq"))
        extra=list(cx.execute("SELECT * FROM founding_150_data ORDER BY seq")) if cx.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='founding_150_data'").fetchone()[0] else []
        return len(ev),len(extra),hashlib.sha256(json.dumps([ev,extra]).encode()).hexdigest()

class Player:
    def __init__(self,game,db):self.game,self.db,self.ms=game,db,[]
    def send(self,q,good=True):
        t=time.perf_counter()
        s=run(self.game,"founding","--db",self.db,"--json",json.dumps(q),ok=good)
        self.ms.append((time.perf_counter()-t)*1000)
        return json.loads(s) if good else s
    def view(self,a):return self.send(dict(method="view",actor=a))
    def req(self,a,p,kind,**kw):
        v=self.view(a);return dict(method="act",scope=v["scope"],expected_revision=v["revision"],expected_minute=v["now_minute"],actor=a,product=p,op=dict(kind=kind,**kw),request_id=f"test:{v['revision']}:{a}:{kind}")
    def act(self,a,p,kind,**kw):return self.send(self.req(a,p,kind,**kw))
    def refuse(self,q,why):
        old=snap(self.db);err=self.send(q,False);assert why in err and snap(self.db)==old,(why,err)
    def use(self,a,p,data,good=True):return self.send(dict(method="use",scope=self.view(a)["scope"],actor=a,product=p,data=data),good)

def controlled(game,stock,seed):
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp);db=root/"played.db"
        run(stock,"new","--db",db,"--seed",seed,"--residents",48)
        run(stock,"run","--db",db,"--days",2,"--mind","mock","--parallel",0)
        control=root/"control.db";run(stock,"fork","--db",db,"--out",control)
        player=Player(game,db);og=snap(db);allv=[]
        for a in range(1,49):
            try: v=player.view(a)
            except AssertionError: continue
            if v["cash_minor"]>=1000:allv.append((a,v))
        groups=defaultdict(list)
        for a,v in allv:groups[v["city"]].append((a,v))
        def ordinary(v):return v["companies_founded"]==0 and v["profession"] not in {None,"entrepreneur","pensioner","student","unemployed"}
        group=max((g for g in groups.values() if len(g)>=6 and any(ordinary(v) for _,v in g)),key=len)
        worker=next(a for a,v in group if ordinary(v))
        lead,mate,buyer,buyer2,outsider=([x for x,v in group if x!=worker])[:5]
        foreign=next(x for x,v in allv if v["city"]!=group[0][1]["city"])
        before={x:player.view(x) for x in (lead,mate,buyer,buyer2,worker)}
        assert snap(db)==og and snap(control)==og
        terms=dict(title="Одинаковое имя",form="cooperative",service="distinct",price_minor=101)
        q=player.req(lead,0,"start",**terms);started=player.send(q);p=started["product"]
        state=snap(db);retry=player.send(q)
        assert (retry["seq"],retry["product"],retry["original_cost_minutes"],retry["charged_now_minutes"])==(p,p,15,0) and snap(db)==state
        player.refuse(player.req(lead,p,"invite",resident=foreign,bps=100,duty="check"),"invitation unavailable")
        player.refuse(dict(q,op=dict(q["op"],title="Другое имя")),"request conflict")
        player.refuse(dict(q,expected_revision=started["seq"]),"request conflict")
        player.refuse(dict(q,request_id="new-stale"),"stale")
        player.refuse(dict(q,expected_minute=q["expected_minute"]+1,request_id="changed-clock"),"stale clock")
        copy=root/"copy.db";run(game,"fork","--db",db,"--out",copy);other=Player(game,copy)
        other.refuse(q,"wrong save");assert other.view(lead)["agreements"]==player.view(lead)["agreements"]
        assert player.view(outsider)["agreements"]==[] and player.view(outsider)["catalog"]==[]
        player.refuse(player.req(outsider,p,"work"),"product unavailable")
        player.refuse(player.req(lead,p,"ready"),"prototype unavailable")
        player.act(lead,p,"invite",resident=worker,bps=1800,duty="design")
        assert player.view(worker)["offers"][0]["terms"]["bps"]==1800
        player.act(worker,p,"decline");player.act(worker,0,"career",allow_founding=False);wv=player.view(worker)
        assert wv["allow_founding"] is False
        player.refuse(player.req(worker,0,"start",**dict(terms,form="solo")),"employee-only")
        assert (wv["companies_founded"],wv["profession"],wv["employer"])==tuple(before[worker][k] for k in ("companies_founded","profession","employer"))
        player.refuse(player.req(lead,p,"invite",resident=worker,bps=900,duty="design"),"invitation unavailable")
        player.act(lead,p,"invite",resident=mate,bps=3333,duty="build")
        player.refuse(player.req(lead,p,"invite",resident=outsider,bps=7000,duty="check"),"insufficient unpromised")
        player.act(mate,p,"accept")
        # A database write failure AFTER the native event insert must roll back both changes.
        with sqlite3.connect(db) as cx:cx.execute("CREATE TRIGGER simulated_interrupt BEFORE INSERT ON founding_150_data BEGIN SELECT RAISE(ABORT,'test interruption'); END")
        player.refuse(player.req(lead,p,"work"),"test interruption")
        with sqlite3.connect(db) as cx:cx.execute("DROP TRIGGER simulated_interrupt")
        player.act(lead,p,"work");player.act(lead,p,"work")
        player.refuse(player.req(lead,p,"ready"),"needs actual contributions")
        player.act(mate,p,"work");player.act(lead,p,"ready")
        assert player.view(lead)["cash_minor"]==before[lead]["cash_minor"]-150
        assert player.view(mate)["cash_minor"]==before[mate]["cash_minor"]-75
        assert player.use(buyer,p,[2,3,2],False)
        q=player.req(buyer,p,"buy")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex: twins=list(ex.map(player.send,[q,q]))
        assert sum(not t["replayed"] for t in twins)==1
        assert player.use(buyer,p,[2,3,2])["result"]==2 and player.use(buyer,p,[])["result"]==0
        assert player.view(buyer)["cash_minor"]==before[buyer]["cash_minor"]-101
        assert player.view(lead)["cash_minor"]==before[lead]["cash_minor"]-150+68
        assert player.view(mate)["cash_minor"]==before[mate]["cash_minor"]-75+33
        player.refuse(player.req(lead,p,"leave"),"handover or close")
        player.act(lead,p,"nominate",resident=mate);player.refuse(player.req(outsider,p,"take_lead"),"product unavailable")
        player.act(mate,p,"take_lead");player.act(lead,p,"leave");assert not player.view(lead)["agreements"]
        player.act(buyer2,p,"buy")
        ag=player.view(mate)["agreements"][0]
        assert ag["paid_minor"]=={str(lead):68,str(mate):134} and ag["work_minutes"]=={str(lead):60,str(mate):30}
        assert ag["members"]=={str(mate):{"duty":"build","bps":10000}} and ag["founder"]==lead and ag["lead"]==mate
        player.act(mate,p,"close")
        assert player.view(buyer)["catalog"]==[] and "service unavailable" in player.use(buyer,p,[4],False)
        solo=player.act(lead,0,"start",**dict(terms,form="solo"))["product"]
        assert solo!=p
        player.refuse(player.req(lead,solo,"invite",resident=mate,bps=1,duty="check"),"invitation unavailable")
        player.act(lead,solo,"close")
        player.refuse(player.req(lead,0,"start",**dict(terms,form="company",company=999999)),"choose an existing studio")
        # No malformed or abandoned write may silently look successful.
        broken=root/"broken.db";run(game,"fork","--db",db,"--out",broken)
        with sqlite3.connect(broken) as cx:cx.execute("DELETE FROM founding_150_data WHERE seq=?",(p,))
        assert "missing founding receipt" in Player(game,broken).send(dict(method="view",actor=lead),False)
        assert "missing founding receipt" in run(game,"report","--db",broken,ok=False)
        # Unmodified stock still reopens the paid native effects and can run on a copy.
        run(stock,"report","--db",db);act_copy=root/"stockcanrun.db";run(stock,"fork","--db",db,"--out",act_copy)
        run(stock,"run","--db",act_copy,"--days",1,"--parallel",0);after_stock=Player(game,act_copy).view(mate)
        assert after_stock["agreements"][0]["closed"]
        off=root/"off.db";run(stock,"fork","--db",control,"--out",off)
        for b,x in [(stock,control),(game,off)]:run(b,"run","--db",x,"--days",2,"--mind","mock","--parallel",0)
        assert snap(control)==snap(off)
        return dict(seed=seed,manual=True,before=og,after=snap(db),prototype_minutes=90,materials_minor=225,price=101,
                    payments=ag["paid_minor"],ordinary_worker=wv["profession"],worker_companies=wv["companies_founded"],second_payment_after_exit=101,native_reopened=True,off_digest=snap(off)[2],
                    calls=len(player.ms),median_cli_ms=round(statistics.median(player.ms),2),max_cli_ms=round(max(player.ms),2),db_bytes=db.stat().st_size)

def natural(game,seed,days=10):
    with tempfile.TemporaryDirectory() as td:
        db=Path(td)/"a.db";run(game,"new","--db",db,"--seed",seed,"--residents",20)
        repeat=Path(td)/"repeat.db";run(game,"fork","--db",db,"--out",repeat)
        t=time.perf_counter()
        run(game,"run","--db",db,"--days",days,"--parallel",0,"--founding")
        seconds=time.perf_counter()-t
        run(game,"run","--db",repeat,"--days",days//2,"--parallel",0,"--founding")
        run(game,"run","--db",repeat,"--days",days-days//2,"--parallel",0,"--founding")
        assert snap(repeat)==snap(db)
        with sqlite3.connect(db) as c:
            n=c.execute("select count(*) from sqlite_master where name='founding_150_data'").fetchone()[0]
            ops=[json.loads(op)["kind"] for op, in c.execute("select op from founding_150_data order by seq")] if n else []
        return dict(seed=seed,days=days,seconds=round(seconds,3),natural_ops=ops,digest=snap(db)[2],restart_equal=True)

def company(game,stock):
    with tempfile.TemporaryDirectory() as td:
        db=Path(td)/"company.db"
        run(stock,"new","--db",db,"--seed",150007,"--residents",40);run(stock,"run","--db",db,"--days",120,"--parallel",0)
        x=Player(game,db)
        for a in range(1,41):
            try:v=x.view(a)
            except AssertionError:continue
            if v["owned_companies"]:
                firm=v["owned_companies"][0];p=x.act(a,0,"start",title="Действующая студия",form="company",company=firm,service="count",price_minor=50)["product"]
                ss=x.view(a);assert ss["owned_companies"]==v["owned_companies"] and ss["agreements"][0]["company"]==firm
                x.act(a,p,"close");assert x.view(a)["owned_companies"]==v["owned_companies"]
                return dict(seed=150007,firm=firm,owner=a,studio_product=p,closed_product_not_company=True)
        raise AssertionError("no operating, eligible company")

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--game",type=Path,required=True);ap.add_argument("--stock",type=Path,required=True)
    ap.add_argument("--seed",type=int,default=150001);ap.add_argument("--company",action="store_true");a=ap.parse_args()
    g,s=a.game.resolve(),a.stock.resolve()
    print(json.dumps(controlled(g,s,a.seed)),flush=True);print(json.dumps(natural(g,a.seed)),flush=True)
    if a.company:print(json.dumps(company(g,s)),flush=True)
