#!/usr/bin/env python3
"""Owner route using real CLI processes and synthetic R6 journals. No real transfers."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing

if not __debug__:raise RuntimeError("Need assertions")
PERIOD = 28 * 1440
def call(argv, request=None, code=0, enabled=False):
    env = {k:v for k,v in os.environ.items() if not k.startswith("AIWORLD_")}
    if enabled:
        env["AIWORLD_SUPPORT"] = "1"
    with tempfile.TemporaryFile() as inp, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        if request is not None:
            inp.write(json.dumps(request,ensure_ascii=False).encode())
            inp.seek(0)
        start=time.monotonic()
        p=subprocess.Popen(argv,env=env,stdin=inp,stdout=out,stderr=err)
        _,status,usage=os.wait4(p.pid,0)
        p.returncode=os.waitstatus_to_exitcode(status)
        duration=round((time.monotonic()-start)*1000,2)
        out.seek(0); err.seek(0)
        data=out.read().decode()
        if p.returncode!=code:
            raise RuntimeError((p.returncode,argv,data,err.read().decode(),request))
        return data, {"ms":duration,"rss_kib":usage.ru_maxrss}

def run(binary,db,days):
    return call([binary,"run","--db",db,"--days",str(days),"--parallel","0"])[1]

def rows(db):
    with closing(sqlite3.connect(db)) as cx:
        assert cx.execute("pragma integrity_check").fetchone()==("ok",)
        return list(cx.execute("select seq,t,kind,subject,payload from events order by seq"))

def digest(items):
    return hashlib.sha256(json.dumps(items,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

def personal(events):
    actions=[a for _,_,kind,_,p in events if kind=="action_resolved" for a in json.loads(p)["actions"] if a["ok"]]
    return {"all_ok":len(actions),"meet":sum(a["primitive"]["kind"]=="meet" for a in actions),
        "leisure":sum(a["primitive"]["kind"]=="leisure" for a in actions),
        "minutes":sum(a["minutes"] for a in actions),
        "sponsorships":sum(k=="creator_income" for _,_,k,_,_ in events)}

def exercise(args,seed,root):
    stock,core,cli=args.stock,args.bin_dir/"aiworld",args.bin_dir/"aiworld-support"
    old=root/"old.db"
    call([stock,"new","--db",old,"--residents","16","--seed",str(seed)])
    run(stock,old,7)
    saved=rows(old)
    deceased={x[3] for x in saved if x[2]=="died"}
    adults=[x[3] for x in saved if x[2]=="born" and x[3] not in deceased and json.loads(x[4])["born"] <= -18*365.25*1440]
    author,free,member,patron=adults[:4]
    dbs={k:root/(k+".db") for k in ["base","aa","off","on"]}
    for dest in dbs.values():shutil.copyfile(old,dest)
    on=dbs["on"]
    def view(actor=None,channel=None):
        av=[cli,"--db",on]
        if actor:av+=["--player",str(actor)]
        if channel:av+=["--channel",str(channel)]
        return json.loads(call(av,enabled=True)[0])
    def wallet():
        return {str(k):view(k)["cash_minor"] for k in [author,free,member,patron]}
    def confirm(ledger):
        for actor,expected in ledger.items():
            assert view(int(actor))["cash_minor"]==expected,(actor,expected)
    def submit(request, code=0, db=on):
        return json.loads(call([cli,"--db",db,"--player",str(request["actor"]),"--execute"],
              request=request,code=code,enabled=True)[0])
    def act(a,ch,kind,quote=0,**kw):
        nonlocal head
        req=dict(world_id=head["world_id"],actor=a,channel=ch,request_id="c"+str(head["revision"]),
             expected_minute=head["minute"],expected_revision=head["revision"],quote_minor=quote,
             action=dict(kind=kind,**kw))
        result=submit(req)
        assert result["accepted"] and result["reason"]=="applied" and result["amount_minor"]==quote
        assert result["event_refs"]==[head["revision"]+1] and result["cost_minutes"]==0
        seq=head["revision"]=result["revision"]
        log.append({"seq":seq,"kind":kind,"actor":a,"channel":ch,"quote":quote,"at":head["minute"]})
        return seq,req
    def promise(tier,days):
        return act(author,sub,"promise",title="Ноты • "+tier,tier=tier,due_minute=start+1440*days)[0]
    def publish(what):
        return act(author,sub,"publish",issue=what,body="Партия-"+str(what))[0]
    def rights(a):
        info=view(a,sub)
        return [x["issue"] for x in info["archive"]],[x["issue"] for x in info.get("inbox",[])]
    checkpoints=[]
    def snapshot(stage):
        info=view(author,sub)
        public=view(None,sub)
        assert "payments" not in public and "inbox" not in public
        assert all(("Партия-"+str(i)) not in json.dumps(public,ensure_ascii=False) for i in [two,three])
        checkpoints.append({
            "stage":stage,"minute":info["minute"],"revision":info["revision"],
            "calendar":info["calendar"],"owed":{str(p["payment"]):p["outstanding"] for p in info["payments"]},
            "membership": [view(a,sub).get("membership") for a in (free,member,patron)],
            "visible":[rights(a) for a in (None,free,member,patron)]
        })
    def reject(req):
        result=submit(req,2)
        assert not result["accepted"] and not result["event_refs"] and result["amount_minor"]==0
        return result["reason"]
    disabled=call([cli,"--db",on],code=1)
    assert not disabled[0]
    head=view();start=head["minute"]
    assert head["channels"]==[] and rows(on)==saved
    log=[]
    sub,_=act(author,None,"open",service="substack",name="Ноты",member_minor=101,patron_minor=304)
    pat,_=act(author,None,"open",service="patreon",name="Ноты",member_minor=101,patron_minor=304)
    one,two,three=promise("free",2),promise("member",7),promise("patron",21)
    initial=wallet()
    _,req=act(free,sub,"join",tier="free")
    assert not submit(req,2,dbs["off"])["accepted"]
    mp,req=act(member,sub,"join",101,tier="member")
    retry=submit(req)
    assert retry["event_refs"]==[mp] and retry["reason"]=="replayed"
    assert reject(dict(req,quote_minor=102))=="conflicting retry"
    pp,_=act(patron,sub,"join",304,tier="patron")
    publish(one);publish(two)
    assert rights(None)==([one],[]) and rights(free)==([one],[one])
    assert rights(member)==([one,two],[one,two]) and rights(patron)==rights(member)
    after=initial.copy()
    for reader,amount in [(member,101),(patron,304)]:
        after[str(reader)]-=amount;after[str(author)]+=amount
    confirm(after)
    snapshot("start")
    timings={}
    order=["on","off","aa","base"] if seed%2 else ["base","aa","off","on"]
    for k in order:timings[k]=run(stock if k in {"base","aa"} else core,dbs[k],14)
    control=rows(dbs["base"])
    assert control==rows(dbs["off"])==rows(dbs["aa"])
    head=view();assert head["minute"]==start+PERIOD//2
    before_upgrade=wallet()
    up,req=act(member,sub,"upgrade",102,period=mp,tier="patron")
    assert submit(req)["event_refs"]==[up]
    assert view(member,sub)["membership"]["until"]==start+PERIOD
    act(patron,sub,"cancel",period=pp)
    publish(three)
    assert rights(member)==([one,two,three],[one,two,three])
    assert rights(patron)==rights(member) and rights(free)==([one],[one])
    snapshot("upgrade")
    act(author,sub,"refund",203,payment=mp)
    assert rights(member)==([one],[one])
    t,_=act(free,pat,"tip",17,amount_minor=17)
    bal=view(free)["cash_minor"]
    too_much=max(1,bal+1)
    rejected=reject(dict(req,channel=pat,actor=free,request_id="overdraft",expected_revision=head["revision"],
        action={"kind":"tip","amount_minor":too_much},quote_minor=too_much))
    assert rejected=="insufficient funds",rejected
    act(author,pat,"refund",17,payment=t)
    final=before_upgrade.copy()
    final[str(author)]-=101;final[str(member)]+=101
    confirm(final)
    for k in reversed(order):timings[k+"2"]=run(stock if k in {"base","aa"} else core,dbs[k],14)
    assert not view(patron,sub)["membership"]["active"]
    assert rights(patron)==([one],[one])
    assert all(view(a,sub)["archive"]==view(None,sub)["archive"] for a in [member,patron,free])
    control=rows(dbs["base"])
    assert control==rows(dbs["off"])==rows(dbs["aa"])
    snapshot("end")
    observed=rows(on)
    assert saved==rows(old)
    posts=[]
    refs=[]
    for seq,at,kind,subject,payload in observed:
        if kind!="support_v1":continue
        entry=json.loads(payload)["record"]
        assert subject is None and entry["seq"]==seq
        assert entry["payload_version"]==1 and entry["request"]["world_id"]==head["world_id"]
        assert entry["request"]["expected_revision"]==seq-1 and entry["request"]["expected_minute"]==at
        refs.append([seq,entry["promise"],entry["request"]["request_id"]])
        if entry["posting"]:
            posts.append(entry["posting"])
    assert len(posts)==6 and [r[0] for r in refs]==[e["seq"] for e in log]
    normal=lambda xs:[x[1:] for x in xs if x[2]!="support_v1"]
    out={"seed":seed,"world_id":head["world_id"],"checkpoints":checkpoints,"refs":refs,"actors":[author,free,member,patron],"initial_events":len(saved),"baseline_records":len(control),
      "base_sha256":digest(control),"off_and_aa":True,"base_activity":personal(control),"active_activity":personal(observed),
      "active_records":len(observed),"ordinary_match":normal(control)==normal(observed),"timings":timings,
      "bytes":{k:v.stat().st_size for k,v in dbs.items()},"start":start,"end":view()["minute"],
      "wallets":[initial,after,before_upgrade,final],"actions":log,"postings":posts,"insufficient":rejected,
      "price_full":304,"price_remaining":102,"archive_at_end":rights(patron)[0]}
    return out

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--stock",required=True,type=Path)
    p.add_argument("--bin-dir",required=True,type=Path)
    p.add_argument("--pilot",action="store_true")
    args=p.parse_args()
    for seed in [129001] if args.pilot else range(129011,129019):
        with tempfile.TemporaryDirectory(prefix="support129-") as folder:
            print(json.dumps(exercise(args,seed,Path(folder)),ensure_ascii=False,separators=(",",":")),flush=True)
