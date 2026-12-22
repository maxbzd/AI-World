"""Generate artificial R6 worlds via the player CLI; never accepts an existing save."""
import argparse
from collections import Counter,defaultdict
from pathlib import Path
import hashlib
import json
import os
import subprocess
import tempfile
import time

from productcheck import audit, need

def cli(binary, *cmd, refuse=None, env=None):
    p=subprocess.run([str(binary),*map(str,cmd)],text=True,capture_output=True,timeout=120,env=env)
    if refuse is not None:
        need(p.returncode!=0 and refuse in p.stderr,
             f"unexpected refusal for {cmd[0]}: {p.stderr[-250:]}")
        return None
    need(p.returncode==0,f"failed {cmd[0]}: {p.stderr[-350:]}")
    return p.stdout

def run(game,db,days,on):
    cli(game,"run","--db",db,"--days",days,"--mind","mock","--parallel",0,
        *(["--founding"] if on else []))

def digest(r):
    return (r["event_sha256"],r["terms_sha256"],r["now"],r["seq_end"])

def reduced(r):
    return {k:v for k,v in r.items() if k not in ("world","catalog")}

def catalog_view(cat,db,mode):
    v=json.loads(cli(cat,"catalog","--db",db,"--world-id",f"test-{mode}"))
    need(v["shelf"]["mode"]==mode and v["shelf"]["simulation"],"wrong native catalog")
    return {"mode":mode,"live_apps":len(v["shelf"]["apps"]),
            "eligibility":dict(Counter(p["eligibility"] for p in v["developer_only"])),
            "works":v["works"]}

def pair(stock,cat,game,seed):
    def inspect_save(db):return audit(db,game_bin=game,store_bin=game.with_name("aiworld-appstores"))
    with tempfile.TemporaryDirectory(prefix="productcheck155-") as t:
        root=Path(t);base=root/"stock.db";outputs={};initial={}; start=time.perf_counter()
        cli(stock,"new","--db",base,"--residents",20,"--seed",seed)
        original=inspect_save(base)
        run(stock,base,10,False);control=inspect_save(base)
        for mode in ("empty","modern"):
            db=root/(mode+".db");restart=root/(mode+"-restart.db");off=root/(mode+"-off.db")
            cli(cat,"new","--db",db,"--residents",20,"--seed",seed,"--catalog",mode)
            fresh=inspect_save(db)
            need(digest(fresh)==digest(original) and fresh["catalog"]=={"mode":mode,"version":1},
                 "nonmatched generation/configuration")
            need(not fresh["projects"],"pre-seeded project is not autonomous")
            initial[mode]=catalog_view(cat,db,mode)
            for target in (off,restart):
                cli(game,"fork","--db",db,"--out",target)
                need(digest(inspect_save(target))==digest(fresh),"initial fork mismatch")
            run(game,off,10,False);off_record=inspect_save(off)
            need(digest(off_record)==digest(control),"OFF != stock")
            run(game,db,10,True);run(game,restart,5,True);run(game,restart,5,True)
            for x in (db,restart):
                cli(game,"report","--db",x,"--sample",0)
            on=inspect_save(db);again=inspect_save(restart)
            need(digest(on)==digest(again),"uninterrupted != restarted")
            need(on["catalog"]==fresh["catalog"]==again["catalog"],"catalog lost on restart")
            market_env=dict(os.environ,AIWORLD_APPSTORES="1",AIWORLD_GROWTH="1")
            growth=game.with_name("aiworld-growth")
            summary=json.loads(cli(growth,"--db",db,"summary",env=market_env))
            need(summary["revision"]==on["seq_end"] and summary["at"]==on["now"] and summary["simulation"],
                 "growth snapshot not aligned with journal")
            # Probe an actual nonfounder from a valid local resident view, not an invented id.
            founders={x["founder"] for x in on["projects"]}
            ref_use=[]
            for project in on["projects"]:
                if not project["ready_seq"] or project["closed_seq"]:continue
                a=project["founder"]
                v=json.loads(cli(game,"founding","--db",db,"--json",json.dumps({"method":"view","actor":a})))
                request={"method":"use","scope":v["scope"],"actor":a,"product":project["id"],"data":[8,3,8]}
                answer=json.loads(cli(game,"founding","--db",db,"--json",json.dumps(request)))
                need(answer=={"service":project["service"],"result":{"count":3,"distinct":2}[project["service"]]},
                     "natural ready product failed controlled functionality probe")
                ref_use.append({"project":project["id"],"founder_operator_probe":answer})
            probe=None
            for resident in range(1,21):
                if resident in founders:continue
                try:
                    choice=json.loads(cli(growth,"--db",db,"plan","--actor",resident,"--max-minor",101,
                                         "--policy","balanced",env=market_env))
                except ValueError as e:
                    # Upstream may reject a child or an unavailable resident. Other failures are bugs.
                    if not any(k in str(e) for k in ("unavailable","недоступ","взросл","пользователь","житель")):raise
                    continue
                need(choice["now"]==on["now"] and choice["snapshot"]==summary["snapshot"]
                     and choice["world_id"]==summary["world_id"], "wrong market observation")
                try:
                    view=json.loads(cli(game,"founding","--db",db,"--json",json.dumps({"method":"view","actor":resident})))
                except ValueError as e:
                    if "unavailable" in str(e):continue
                    raise
                found=[p["id"] for p in view["catalog"]]
                candidate={"resident":resident,"visible_founding_products":found,"eligible_offers":choice["eligible_offers"],
                           "ticket":choice["ticket"] is not None}
                if probe is None or found:probe=candidate
                if found or not ref_use:break
            need(probe is not None and digest(on)==digest(inspect_save(db)),"no non-mutating nonfounder view")
            outputs[mode]={"controlled_founder_use":ref_use,"native_market":{"products":len(summary["products"]),"active_30d":summary["unique_active_30d"],
                           "probe":probe},"before":initial[mode],"after":catalog_view(cat,db,mode),
                           "off_stock_sha256":off_record["event_sha256"],"restart_equal":True,
                           "on":reduced(on),"bytes":db.stat().st_size}
        need(initial["empty"]["eligibility"]!=initial["modern"]["eligibility"],
             "no configured catalog contrast")
        ready=[p for p in outputs["empty"]["on"]["projects"] if p["ready_seq"]]
        qualifies=any(p["founder"]!=q["founder"] and p["service"]!=q["service"] for p in ready for q in ready)
        gates={"distinct_release_in_empty_world":qualifies,
               "real_starter_competition":initial["modern"]["live_apps"]>initial["empty"]["live_apps"],
               "founding_to_market_identity":"not provided by these pins",
               "natural_repeat_with_verified_utility":"no auditable native receipt",
               "monopoly":"not estimable without comparable active products and observation windows"}
        return {"seed":seed,"assessment":gates,"days":10,"residents":20,"generation":{
                   "event_sha256":original["event_sha256"],"events":original["seq_end"]},
                "stock":reduced(control),"modes":outputs,
                "gameplay_event_equality":digest(outputs["empty"]["on"])==digest(outputs["modern"]["on"]),
                "live_platform_contrast":initial["empty"]["live_apps"]!=initial["modern"]["live_apps"],
                "origin":"closed temporary directory; only new/fork/catalog/run/report; no manual founder",
                "elapsed_seconds":round(time.perf_counter()-start,3)}

def manual(stock,game,seed,*,inspect_copy=None):
    def inspect_save(db):return audit(db,game_bin=game,store_bin=game.with_name("aiworld-appstores"))
    with tempfile.TemporaryDirectory(prefix="productcheck155-manual-") as t:
        db=Path(t)/"manual.db";cli(stock,"new","--db",db,"--residents",32,"--seed",seed)
        def fx(q,refusal=None):
            result=cli(game,"founding","--db",db,"--json",json.dumps(q),refuse=refusal)
            return json.loads(result) if result else None
        def view(a):return fx(dict(method="view",actor=a))
        def act(a,p,kind,refusal=None,**fields):
            v=view(a)
            return fx(dict(method="act",actor=a,product=p,scope=v["scope"],
                     expected_revision=v["revision"],expected_minute=v["now_minute"],
                     request_id=f'manual155:{v["revision"]}:{a}:{kind}',
                     op=dict(kind=kind,**fields)),refusal)
        groups=defaultdict(list)
        for a in range(1,33):
            try:v=view(a)
            except ValueError as e:
                if "unavailable" not in str(e):raise
                continue
            if v["cash_minor"]>1000:groups[v["city"]].append(a)
        founder,failed,visitor=max(groups.values(),key=len)[:3]
        terms=dict(form="solo",price_minor=101,title="Одно и то же имя")
        a=act(founder,0,"start",service="distinct",**terms)["product"]
        b=act(failed,0,"start",service="count",**terms)["product"]
        need(a!=b,"name collapsed two distinct projects")
        refused=inspect_save(db);act(founder,a,"ready",refusal="prototype needs actual contributions")
        need(digest(inspect_save(db))==digest(refused),"refusal changed world")
        for _ in range(3):act(founder,a,"work")
        act(founder,a,"ready");act(failed,b,"close")
        def use(refusal=None):
            v=view(visitor)
            return fx(dict(method="use",scope=v["scope"],actor=visitor,product=a,data=[8,3,8]),refusal)
        first=inspect_save(db); use("service unavailable")
        need(digest(inspect_save(db))==digest(first),"unauthorized read changed world")
        money=view(visitor)["cash_minor"]; sale=act(visitor,a,"buy")
        need(view(visitor)["cash_minor"]==money-101,"missing native debit")
        def measured_use():
            before=inspect_save(db);answer=use();after=inspect_save(db)
            need(answer=={"result":2,"service":"distinct"} and digest(before)==digest(after),
                 "use did not produce expected answer or observer changed world")
            return {"at":before["now"],"seq_before_and_after":before["seq_end"],"result":answer["result"]}
        hits=[measured_use()];run(game,db,1,False);hits.append(measured_use())
        need(hits[0]["at"]//1440<hits[1]["at"]//1440,"not a distinct day")
        final=inspect_save(db)
        other=Path(t)/"fork.db";cli(game,"fork","--db",db,"--out",other)
        stale={"method":"use","scope":view(visitor)["scope"],"actor":visitor,"product":a,"data":[1,2]}
        cli(game,"founding","--db",other,"--json",json.dumps(stale),refuse="wrong save")
        need(digest(final)==digest(inspect_save(other)),"cross-world request changed fork")
        cli(game,"report","--db",db,"--sample",0)
        need([p["ready_seq"] is not None for p in final["projects"]]==[True,False]
             and final["closed_before_ready"]==1 and final["founding_uses"] is None,
             "origin, unrecorded use or pre-market failure confused")
        if inspect_copy:inspect_copy(db)  # optional external QA of the generated disposable save
        return {"seed":seed,"assigned":True,"visitor":visitor,"project":a,"other":b,
                "purchase_seq":sale["seq"],"scope_from_other_save_refused":True,"two_operator_invoked_uses":hits,
                "label":"controlled functional use, NOT independent repeat use",
                "result":reduced(final)}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("stock","game","catalog"):
        p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--seed",type=int,required=True)
    p.add_argument("--manual",action="store_true")
    args=p.parse_args();stock,cat,game=[b.resolve(strict=True) for b in (args.stock,args.catalog,args.game)]
    hashes={k:hashlib.file_digest(b.open("rb"),"sha256").hexdigest()
            for k,b in (("stock",stock),("catalog",cat),("game",game))}
    data={"binaries":hashes,"pair":pair(stock,cat,game,args.seed)}
    if args.manual:data["manual"]=manual(stock,game,args.seed)
    print(json.dumps(data,ensure_ascii=False,indent=2))
