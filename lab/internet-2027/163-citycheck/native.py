"""Only generates temporary synthetic worlds. No external provider, import, or export."""
import argparse, collections, contextlib, hashlib, json, os, pathlib, socket, sqlite3, subprocess, tempfile, time, urllib.error, urllib.request
from citycheck import Appointment, Mismatch, demand, observe
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
BASE="5f3e190d7498f94ad6a0635a7e2181822f46b224"
FEATURE="b98a9ab481ab2909b3a2b714e5a55bd44a830990"
def norm(v):return json.dumps(v,ensure_ascii=False,separators=(",",":"),sort_keys=True)
def hashed(buf):return hashlib.sha256(buf).hexdigest()
def run(binary,*args,ok=True):
    r=subprocess.run([str(binary),*map(str,args)],capture_output=True,text=True,timeout=90)
    if ok and r.returncode:raise RuntimeError(f"{Path(binary).name} {args[0]}: {r.stderr[-700:]}")
    return r
@contextlib.contextmanager
def desktop(app,source,folder):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1",0));port=probe.getsockname()[1]
    root=f"http://127.0.0.1:{port}"
    proc=subprocess.Popen([str(app),"--data",str(folder),"--port",str(port),"--no-browser"],env=dict(os.environ,AIWORLD_HOME=str(source),AIWORLD_NO_BROWSER="1"),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def api(path,data=None):
        req=urllib.request.Request(root+path,headers={"Content-Type":"application/json","X-AIWorld":"1"},data=None if data is None else norm(data).encode())
        try:
            with urllib.request.urlopen(req,timeout=40) as f:return json.load(f)
        except urllib.error.HTTPError as ex:raise RuntimeError((path,ex.code,ex.read(500))) from ex
    try:
        for _ in range(150):
            if proc.poll() is not None:raise RuntimeError("desktop process exited")
            try:
                if api("/app/api/ping")["pid"]==proc.pid:break
            except (OSError,ValueError,RuntimeError):pass
            time.sleep(.05)
        else:raise RuntimeError("own desktop did not start")
        api("/app/api/settings",{"mode":"mock","check_updates":False})
        yield root,api
    finally:
        proc.terminate();proc.wait(timeout=15)
def rows(db):
    with contextlib.closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)) as c:
        return c.execute("select seq,t,kind,subject,payload from events order by seq").fetchall()
def clone(src,dst):
    demand(not dst.exists(),"overwrite")
    with contextlib.closing(sqlite3.connect(src.resolve().as_uri()+"?mode=ro",uri=True)) as c,contextlib.closing(sqlite3.connect(dst)) as d:c.backup(d)
def make_family(api,profile,seed):
    world=api("/app/api/worlds",dict(name="Вымышленный город "+str(seed),residents=24,seed=seed,studio=True))
    demand(world["opened"] is True,"open world");wid=world["id"];path="/app/api/studio/"+wid
    info=api(path+"/prepare",{"offline":True})
    people=info["people"];demand(len(people)==24 and not any(p["real"] for p in people),"synthetic people")
    city="kyiv";district=info["cities"][city][0];other="warsaw";roles=[]
    for i,p in enumerate(people[:5]):
        p.update(city=other if i==3 else city,district=info["cities"][other][0] if i==3 else district,age=32+i,cash=3000.0);roles.append(p["id"])
    # Explicit marriage through the real studio, not a marriage inferred from nearby residents.
    rel={"from":roles[0],"to":roles[2],"kind":"брак","story":"Вымышленная семья для проверки","scores":[65,70,60,0,65,0]}
    demand(api(path+"/start",dict(revision=info["revision"],people=people,photos={},scenario={"links":[rel],"firms":[]}))["ok"] is True,"studio start")
    api("/app/api/world/close",{})
    return profile/"worlds"/wid/"world.db",Appointment(*roles[:4],city,district),roles[4]
def witness(db,k):
    rr=rows(db)
    for s,t,kind,who,raw in rr:
        e=json.loads(raw)
        if kind=="effects" and e.get("cause")=="family":
            if any(owner==k.host and fx.get("type")=="couple" and fx["with"]==k.guest and fx["status"]=="married" for owner,fx in e["effects"]):return s
    raise Mismatch("registered family missing")
def run_case(app,game,stock,source,seed):
    with tempfile.TemporaryDirectory(prefix="citycheck163-") as tmp:
        top=Path(tmp);profile=top/"profile";pack=source/"data/world/kyiv-2019"
        with desktop(app,source,profile) as (_,api):base,k,rival=make_family(api,profile,seed)
        family_seq=witness(base,k);original=rows(base)
        new=top/"ordinary.db";run(stock,"new","--db",new,"--seed",seed,"--residents",24,"--pack",pack)
        orig_new=rows(new)
        ordinary_off,ordinary_on=[top/(s+".db") for s in ["ordinary-off","ordinary-on"]]
        clone(new,ordinary_off);clone(new,ordinary_on)
        def advance(exe,db,days):run(exe,"run","--db",db,"--pack",pack,"--mind","mock","--parallel",0,"--days",days)
        advance(stock,new,1);one=rows(new)
        first=next(json.loads(r[4])["id"] for r in orig_new if r[2]=="born");ordinary=collections.Counter(r[2] for r in one[len(orig_new):] if r[3]==first)
        on,off,stockoff,remote=[top/(v+".db") for v in ["online","module_off","stock","remote"]]
        for db in (on,off,stockoff):clone(base,db)
        def command(db,body,ok=True):
            r=run(game,"concert160","--db",db,"--json",norm(body),ok=ok)
            if ok:return json.loads(r.stdout)
            demand(r.returncode!=0,"expected rejection");return r.stderr
        def view(db,actor):return command(db,dict(type="view",actor=actor))
        i=0
        def req(db,a,op,**kwargs):
            nonlocal i
            v=view(db,a);i+=1
            return dict(type="act",actor=a,world_id=v["world_id"],expected_revision=v["revision"],expected_now=v["now"],request_id=f"city163-{i}",op=dict(kind=op,**kwargs))
        def act(db,a,op,**kwargs):return command(db,req(db,a,op,**kwargs))
        advance(game,ordinary_off,1);demand(rows(ordinary_off)==one,"ordinary OFF mismatch")
        act(ordinary_on,first,"enable");pre_day=len(rows(ordinary_on));advance(game,ordinary_on,1)
        ord_after=rows(ordinary_on)[pre_day:];ord_view=view(ordinary_on,first)
        day_compare={"only_intervention":"enable isolated #160 service; no appointments created by test","stock_off_journal_equal":True,"off_actor_events":dict(ordinary),"on_actor_events":dict(collections.Counter(row[2] for row in ord_after if row[3]==first)),"on_world_day_events":len(ord_after),"on_concerts":len(ord_view["concerts"]),"on_minutes":ord_view["now"]}
        start=view(on,k.host);demand(not start["enabled"] and not start["concerts"],"default off")
        origins={x["id"]:(x["city"],x["district"]) for x in start["people"]}
        act(on,k.host,"enable");act(on,k.host,"publish",service="Eventbrite",title="Семейный вечер",venue="Местный зал",artist=k.artist,start=k.start,minutes=k.duration,capacity=1,price_minor=k.price,work=None);act(on,k.artist,"confirm_set",concert=1)
        clone(on,remote);ticket=req(on,k.guest,"buy",concert=1)
        race=top/"race.db";clone(on,race)
        initial_cash={a:view(race,a)["cash_minor"] for a in (k.guest,rival)}
        queries=[req(race,a,"buy",concert=1) for a in (k.guest,rival)]
        def compete(q):return run(game,"concert160","--db",race,"--json",norm(q),ok=False)
        with ThreadPoolExecutor(2) as ex:out=list(ex.map(compete,queries))
        demand(sorted(x.returncode==0 for x in out)==[False,True],"racing one slot")
        losing=queries[next(j for j,r in enumerate(out) if r.returncode!=0)]["actor"]
        race_before=rows(race)
        demand("Все места" in command(race,req(race,losing,"buy",concert=1),False) and race_before==rows(race),"race reconciliation")
        demand(view(race,k.host)["concerts"][0]["sold"]==1,"race capacity")
        demand(all(initial_cash[a]-view(race,a)["cash_minor"]==(0 if a==losing else k.price) for a in initial_cash),"race wallets")
        demand("Другой мир" in command(remote,ticket,False),"world crossing")
        remote_start=view(remote,k.distant)["cash_minor"]
        remote_receipt=act(remote,k.distant,"buy",concert=1)
        demand(remote_start-view(remote,k.distant)["cash_minor"]==k.price and remote_receipt["accepted"],"remote debit")
        remote_count=len(rows(remote))
        demand("не в городе" in command(remote,req(remote,k.distant,"plan",concert=1),False),"remote attendance")
        demand(len(rows(remote))==remote_count and view(remote,k.distant)["cash_minor"]==remote_start-k.price,"rejected attendance modified wallet")
        advance(game,remote,1);demand(view(remote,k.distant)["concerts"][0]["own"]["seat"]=="absent","remote did not attend")
        before=view(on,k.guest)["cash_minor"];paid=command(on,ticket);count=len(rows(on))
        after_first=view(on,k.guest)["cash_minor"];demand(before-after_first==k.price,"first debit")
        before_refusal=view(on,rival)["cash_minor"]
        again=command(on,ticket);demand(again["repeated"] and paid["event_ref"]==again["event_ref"] and len(rows(on))==count and before-view(on,k.guest)["cash_minor"]==k.price,"replay")
        demand("Все места" in command(on,req(on,rival,"buy",concert=1),False) and len(rows(on))==count,"last seat")
        demand(view(on,rival)["cash_minor"]==before_refusal and view(on,k.guest)["cash_minor"]==after_first,"failed/purchase wallets")
        act(on,k.guest,"plan",concert=1);advance(game,on,1)
        snap=rows(on);host=view(on,k.host)["concerts"][0];guest=view(on,k.guest)["concerts"][0];distant=view(on,k.distant)["concerts"][0];scope=(k,host,guest,distant,origins)
        evidence=observe(snap,*scope)
        damaged=mutations(snap,scope)
        advance(game,on,6);advance(game,off,7);advance(stock,stockoff,7)
        off_rows=rows(off);ref=rows(stockoff);online=rows(on)
        week=view(on,k.host);demand(week["now"]==start["now"]+7*1440==view(off,k.host)["now"],"seven-day horizon")
        demand(observe(online,k,week["concerts"][0],view(on,k.guest)["concerts"][0],view(on,k.distant)["concerts"][0],origins)==evidence,"week reconciliation")
        # Exact byte-for-byte rows, not just matching counts. All reads completed after close/restart.
        demand(ref==off_rows,"off/stock divergence");demand(rows(base)==original,"original save changed")
        demand(not view(off,k.guest)["concerts"] and witness(off,k)==witness(on,k)==family_seq,"family retention")
        def counts(rr):return {str(a):dict(collections.Counter(row[2] for row in rr[len(original):] if row[3]==a)) for a in [k.host,k.guest]}
        return {"seed":seed,"residents":24,"base":BASE,"isolated":FEATURE,"ordinary_unedited_stock_day":{"actor":first,"new_events":len(one)-len(orig_new),"actor_events":dict(ordinary),"paired_service_control":day_compare},"family_controlled":{"members":[k.host,k.guest],"relation_source_seq":family_seq,"before_events":len(original),"days":7,"minutes_elapsed":week["now"]-start["now"],"ticket_reconciled_through_day_7":True,"off_equals_stock_exactly":True,"off_events":len(off_rows),"on_events":len(online),"off_family_events":counts(off_rows),"on_family_events":counts(online),"off_journal":hashed(norm(off_rows).encode()),"on_journal":hashed(norm(online).encode()),"scope_seals":sum(row[2]=="god" and json.loads(row[4]).get("note","").startswith("Афиша №160 v1:") for row in online),"economic_and_other_nonseal_rows":hashed(norm([row for row in online if not (row[2]=="god" and json.loads(row[4]).get("note","").startswith("Афиша №160 v1:"))]).encode()),"source_unchanged":True},"day_one_ticket":dict(evidence,request_ref=paid["event_ref"],remote_plan_denied=True,remote_absent=True,second_seat_refused=True,concurrent_last_seat_winners=1,repeat_same_ref=True),"damage":damaged,"whole_internet_on_off":None,"street_route":None,"month_accepted":False}
def mutations(rr,scope):
    k,host,guest,distant,orig=scope;tests={}
    def refuse(name,rows_,params):
        try:observe(rows_,*params)
        except Mismatch as e:tests[name]=str(e)
        else:raise AssertionError(f"damage not detected: {name}")
    cash=next(x for x in rr if x[2]=="effects" and 'Операция афиши' in x[4] and any(d.get("type")=="cash" and d["amount"]<0 for _,d in json.loads(x[4])["effects"]))
    refuse("duplicate_charge",rr+[(rr[-1][0]+1,*cash[1:])],scope)
    refuse("missing_debit",[x for x in rr if x!=cash],scope)
    refuse("teleport_claim",rr,(k,host,guest,distant,{**orig,k.guest:orig[k.distant]}))
    refuse("capacity",rr,(k,{**host,"sold":2},{**guest,"sold":2},{**distant,"sold":2},orig))
    def visit_damage(name,tweak):
        staged=[]
        for row in rr:
            seq,t,kind,subject,raw=row;e=json.loads(raw)
            if kind=="action_resolved" and subject==k.guest and e.get("intent")=="Концерт":
                tweak(e["actions"][0]);row=(seq,t,kind,subject,norm(e))
            staged.append(row)
        refuse(name,staged,scope)
    visit_damage("checkout_fee_in_physical_visit",lambda a:a["effects"].append([k.guest,{"type":"cash","amount":-k.price}]))
    visit_damage("visit_time_erased",lambda a:a.update(minutes=0))
    visit_damage("visit_without_effect",lambda a:a.update(effects=[]))
    refuse("projection_wrong_host",rr,(k,host,{**guest,"host":k.artist},distant,orig))
    def fake(t,kind,actor,fields):
        return rr+[(rr[-1][0]+1,t,kind,actor,norm(dict(type=kind,id=actor,**fields)))]
    refuse("previsit_move_city",fake(k.start-1,"effects",k.guest,{"cause":"переезд","effects":[[k.guest,{"type":"move_city","city":orig[k.distant][0],"district":orig[k.distant][1]}]]}),scope)
    refuse("physical_double_occupancy",fake(k.start,"action_resolved",k.guest,{"intent":"Другая задача","actions":[{"ok":True,"minutes":k.duration,"effects":[],"primitive":{"kind":"spend_time","activity":"work_extra","minutes":k.duration}}]}),scope)
    refuse("renamed_double_debit",fake(0,"effects",k.guest,{"cause":"Комиссия афиши","effects":[[k.guest,{"type":"cash","amount":-k.price}]]}),scope)
    refuse("nested_foreign_seat",rr,(k,host,guest,{**distant,"all_seats":[{"actor":k.guest,"seat":guest["own"]}]},orig))
    refuse("empty",[],scope)
    return tests
def main():
    p=argparse.ArgumentParser();p.add_argument("--app",type=Path,required=True);p.add_argument("--game",type=Path,required=True);p.add_argument("--stock",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--seed",type=int,required=True);p.add_argument("--out",type=Path);args=p.parse_args()
    paths=[x.resolve() for x in (args.app,args.game,args.stock,args.source)]
    source_head=run("git","-C",paths[3],"rev-parse","HEAD").stdout.strip();demand(source_head==FEATURE,"source pin")
    # CLI SHA identifies the baseline only for this machine, not portable reproducible builds.
    demand("concert160" in run(paths[1],"--help").stdout and "concert160" not in run(paths[2],"--help").stdout,"binary roles")
    result=run_case(*paths,args.seed);result["binary_sha256"]={label:hashed(path.read_bytes()) for label,path in zip(("app","game","stock"),paths)}
    out=json.dumps(result,indent=2,sort_keys=True,ensure_ascii=False)+"\n"
    if args.out:args.out.write_text(out)
    else:print(out,end="")
if __name__=="__main__":main()

