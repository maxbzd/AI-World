"""Real subprocesses, separate synthetic worlds and concurrent writes. No remote calls."""
import argparse
import concurrent.futures
import hashlib
import json
import sqlite3
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import uuid4

cli = argparse.ArgumentParser()
cli.add_argument("teamwork", type=Path)
cli.add_argument("fixture", type=Path)
cli.add_argument("--seed", type=int, default=135011)
args = cli.parse_args()
teamwork, fixture = args.teamwork.resolve(), args.fixture.resolve()

def driver(*a):
    return subprocess.check_output([fixture, *map(str,a)], text=True)

def inspect(file, sql):
    with sqlite3.connect(file) as c:
        return c.execute(sql).fetchone()[0]

def run(file, req, ok=True):
    t = time.monotonic()
    r = subprocess.run([teamwork, file], input=json.dumps(req), text=True, capture_output=True)
    elapsed.append(1000*(time.monotonic()-t))
    assert (r.returncode == 0) == ok, (req, r.stderr, r.stdout)
    return json.loads(r.stdout) if ok else r.stderr

def view(actor, file=None):
    return run(file or db, {"method":"view","actor":actor})

def req(actor, op, state=None):
    v = state or view(actor)
    return dict(method="act",scope=v["scope"],actor=actor,key=uuid4().hex,world_rev=v["world_rev"],rev=v["rev"],op=op)

def act(actor, typ, **kw):
    return run(db,req(actor,dict(type=typ,**kw)))["seq"]

def refuse(actor, typ, **kw):
    n=view(actor)["rev"]
    run(db,req(actor,dict(type=typ,**kw)),False)
    assert view(actor)["rev"]==n

def parallel(requests):
    def go(x):
        return subprocess.run([teamwork,db],input=json.dumps(x),capture_output=True,text=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(go,requests))

def owner_space(who,space):
    return next(x for x in view(who)["spaces"] if x["id"]==space)

def join(space,b):
    act(a,"invite",space=space,who=b)
    assert space not in [s["id"] for s in view(b)["spaces"]]
    act(b,"respond",space=space,accept=True)

def motion(space,doc):
    return act(a,"propose",space=space,doc=doc,version=doc,text="Повторная сверка",assignee=b)

def after(space,mm):
    return owner_space(a,space)["motions"][str(mm)]

def copy_save(src,dst):
    with sqlite3.connect(src) as a,sqlite3.connect(dst) as b:
        a.backup(b)

with tempfile.TemporaryDirectory(prefix="135-fiction-") as tmp:
    elapsed=[]
    db=Path(tmp)/"world.db"
    native=json.loads(driver("setup",db,args.seed))
    a,b,f,p=(native[k] for k in ("owner","employee","firm","project"))
    base=view(a); outsider=next(x["id"] for x in base["residents"] if x["id"] not in (a,b))
    def native_digest():
        with sqlite3.connect(db) as c:
            return hashlib.sha256(json.dumps(list(c.execute("select seq,t,payload from events order by seq")),ensure_ascii=False).encode()).hexdigest()
    digest=native_digest()
    assert base["spaces"]==[] and base["enabled"] is False
    assert inspect(db,"select count(*) from sqlite_master where name='teamwork_135'")==0
    refuse(a,"enable")
    act(0,"enable")
    # Controlled storage failure within this synthetic SQLite copy; the exact
    # retry must commit once after the artificial fault has been removed.
    recovered=req(a,dict(type="create",title="Восстановленная запись"))
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TRIGGER test_135_storage BEFORE INSERT ON teamwork_135 BEGIN SELECT RAISE(ABORT,'simulated storage refusal'); END")
    run(db,recovered,False);assert view(a)["rev"]==1 and view(a)["spaces"]==[]
    with sqlite3.connect(db) as conn:conn.execute("DROP TRIGGER test_135_storage")
    first=run(db,recovered);assert first=={"seq":2,"replayed":False}
    assert run(db,recovered)=={"seq":2,"replayed":True}
    refuse(outsider,"create",title="Чужая фирма",firm=f)
    s=act(a,"create",title="Артель",firm=f)
    refuse(a,"invite",space=s,who=outsider)
    join(s,b)
    doc=act(a,"document",space=s,title="Макет",text="RED-135: открытая редакция")
    pinned=act(a,"share",space=s,doc=doc,version=doc)
    lk={"method":"link","scope":base["scope"],"id":pinned}
    assert run(db,lk)=={"title":"Макет","version":doc,"text":"RED-135: открытая редакция"}
    race_state=view(a)
    edits=[req(w,dict(type="edit",space=s,doc=doc,base=doc,text="PRIVATE-"+str(w)),race_state) for w in (a,b)]
    race=parallel(edits)
    assert sorted(r.returncode==0 for r in race)==[False,True], [r.stderr for r in race]
    assert "открытая" in run(db,lk)["text"] and "PRIVATE" not in json.dumps(run(db,lk))
    refuse(b,"edit",space=s,doc=doc,base=doc,text="Устарело")
    assert view(outsider)["spaces"]==[]
    dup=req(b,dict(type="comment",space=s,doc=doc,version=doc,text="Отступы"))
    two=parallel([dup,dup]);rr=[json.loads(r.stdout) for r in two]
    assert len({r["seq"] for r in rr})==1 and sorted(r["replayed"] for r in rr)==[False,True]
    run(db,{**dup,"actor":a},False)
    m=motion(s,doc)
    act(a,"vote",space=s,motion=m,agree=True);refuse(a,"decide",space=s,motion=m)
    act(b,"vote",space=s,motion=m,agree=False);act(a,"decide",space=s,motion=m)
    assert after(s,m)["decision"] is False and after(s,m)["task"]=="none"
    refuse(b,"task",space=s,motion=m,action="accept")
    m2=motion(s,doc);act(b,"vote",space=s,motion=m2,agree=True)
    act(b,"leave",space=s);join(s,b);act(a,"vote",space=s,motion=m2,agree=True)
    refuse(a,"decide",space=s,motion=m2)  # prior membership vote does not count
    act(b,"vote",space=s,motion=m2,agree=True);act(a,"decide",space=s,motion=m2)
    assert after(s,m2)["task"]=="offered"
    refuse(a,"task",space=s,motion=m2,action="accept")
    act(b,"task",space=s,motion=m2,action="accept");act(b,"task",space=s,motion=m2,action="finish")
    m3=motion(s,doc)
    for u in (a,b):act(u,"vote",space=s,motion=m3,agree=True)
    act(a,"decide",space=s,motion=m3);act(b,"leave",space=s);join(s,b)
    refuse(b,"task",space=s,motion=m3,action="accept")
    assert after(s,m3)["task"]=="cancelled"
    project=act(a,"create",title="Исходный проект",project=p);join(project,b)
    ps=owner_space(b,project)
    assert len(ps["native_entries"])==1 and ps["native_entries"][0]["minutes"]==30
    pd=act(a,"document",space=project,title="Лист проекта",text="Второй лист")
    pl=act(a,"share",space=project,doc=pd,version=pd)
    assert native_digest()==digest  # opt-in changes only the private journal
    stale=req(b,dict(type="comment",space=s,doc=doc,version=doc,text="Устаревшее право"))
    driver("dismiss",db,b)
    run(db,stale,False); assert s not in [x["id"] for x in view(b)["spaces"]]
    audit=owner_space(a,s)["audit"];assert any(x["source"]=="native" and x["actor"]==b and x["seq"]>base["world_rev"] for x in audit)
    refuse(a,"invite",space=s,who=b);refuse(b,"comment",space=s,doc=doc,version=doc,text="Нет доступа")
    assert run(db,dup)=={"seq":rr[0]["seq"],"replayed":True}  # no archived text attached
    peer=Path(tmp)/"fork.db";copy_save(db,peer)
    assert view(a,peer)["scope"]!=base["scope"];run(peer,lk,False)
    aview=view(a);assert len(owner_space(a,s)["docs"][str(doc)]["versions"])==2
    driver("close",db,b,p)
    assert project not in [x["id"] for x in view(a)["spaces"]]
    run(db,{**lk,"id":pl},False)
    assert run(db,lk)["version"]==doc
    act(a,"unshare",space=s,link=pinned);run(db,lk,False)
    unlisted=act(a,"share",space=s,doc=doc,version=doc)
    act(0,"disable");assert not view(a)["spaces"];run(db,lk,False)
    act(0,"enable");assert view(a)["spaces"];run(db,lk,False);run(db,{**lk,"id":unlisted},False)
    copy_save(db,Path(tmp)/"cut.db")
    with sqlite3.connect(Path(tmp)/"cut.db") as c:c.execute("delete from teamwork_135 where seq=(select max(seq) from teamwork_135)")
    run(Path(tmp)/"cut.db",{"method":"view","actor":a},False)
    assert inspect(db,"pragma integrity_check")=="ok"
    checked=view(a)
    print(json.dumps({"seed":args.seed,"native_controlled_hire_offers":native["offers"],"sample_size":len(elapsed),
      "cli_ms_median":round(statistics.median(elapsed),2),"cli_ms_p95":round(sorted(elapsed)[int(.95*(len(elapsed)-1))],2),
      "native_events_before":base["world_rev"],"native_events_after":checked["world_rev"],
      "receipts":checked["rev"],"initial_native_digest_unaffected_by_workspace":True,"competing_edits":[1,1],
      "identical_concurrent_calls":[1,1],"dismissal_denied":True,"closed_native_project_revoked_link":True,
      "restored_off_on_and_reopen":True,"truncated_log_denied":True,"failed_transaction_retry_exactly_once":True},indent=2))
