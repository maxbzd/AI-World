"""Exercise the actual JSON CLI in separate processes. Linux, fake old world only."""
import argparse
import json
import os
import sqlite3
import subprocess
import tempfile
from pathlib import Path

def invoke(db, mode, data, *, success=True, enabled=True):
    env=os.environ.copy()
    env["AIWORLD_HOUSING"]="1" if enabled else "0"
    proc=subprocess.run([args.bin/"aiworld-housing","--db",db,*mode],env=env,text=True,
                        input=json.dumps(data),capture_output=True)
    assert (proc.returncode==0)==success,(proc.stdout,proc.stderr)
    if success:
        return json.loads(proc.stdout)
    denial=json.loads(proc.stderr.splitlines()[-1])
    assert not denial["accepted"] and denial["event_refs"]==[]
    return denial["reason"]

def route(seed,folder):
    old=folder/"original.db"
    db=folder/"copy.db"
    for cmd in [["new","--db",old,"--seed",str(seed),"--residents","16"],
                ["run","--db",old,"--days","7","--mind","mock"]]:
        subprocess.run([args.stock,*cmd],stdout=subprocess.DEVNULL,check=True)
    s=json.loads(subprocess.check_output([args.bin/"examples/housing158_lab",old,db,"setup"]))
    actors=s["actors"]
    t=actors["now"]
    query={"dates":{"start":t+1440,"end":t+4320},"stay":"visit","city":"kyiv","district":actors["to"]}
    def read():
        return invoke(db,["search"],query)
    def make(actor,key,action):
        rev=read()
        return {"request_id":key,"actor":actor,"action":action,"world_id":rev["world_id"],
                "expected_revision":rev["revision"],"now_minute":rev["now_minute"]}
    def submit(request,**kwargs):
        return invoke(db,["god","--actor",str(request["actor"]),"--confirm"],request,**kwargs)
    owner,guest,rival=(actors[k] for k in ["owner","guest","rival"])
    empty=read()
    assert not empty["quotes"]
    off=invoke(db,["search"],query,enabled=False,success=False)
    for name,night,deposit in [("airbnb",6000,345),("booking",5100,5000)]:
        cmd=make(owner,name,{"kind":"list","property":actors["property"],
            "terms":{"service":name,"stay":"visit","nightly_minor":night,"deposit_minor":deposit}})
        assert submit(cmd)["accepted"]
    offers=read()["quotes"]
    assert [v["total_minor"] for v in offers]==[12345,15200]
    a=make(guest,"book-a",{"kind":"reserve","quote":offers[0]})
    preview=invoke(db,["god","--actor",str(guest)],a)
    assert not preview["accepted"] and preview["actor_change_minor"]==-12345
    assert read()["revision"]==a["expected_revision"]
    hold=submit(a)
    again=submit(a)
    assert hold["event_refs"]==again["event_refs"] and again["reason"]=="replayed"
    assert read()["quotes"]==[]
    no=submit(make(rival,"book-b",{"kind":"reserve","quote":offers[1]}),success=False)
    cancel=make(guest,"undo",{"kind":"cancel","booking":hold["event_refs"][0]})
    assert submit(cancel)["actor_change_minor"]==12345
    assert submit(cancel)["reason"]=="replayed"
    assert read()["quotes"]==offers
    res=submit(make(guest,"stay",{"kind":"reserve","quote":offers[0]}))
    # New owner commands are now disabled. Existing obligations must still settle.
    for days in [1,2]:
        subprocess.run([args.bin/"aiworld","run","--db",db,"--days",str(days),"--mind","mock"],
                       env=dict(os.environ,AIWORLD_HOUSING="0"),stdout=subprocess.DEVNULL,check=True)
    with sqlite3.connect(f"file:{db}?mode=ro",uri=True) as c:
        rows=c.execute("select seq,t,payload from events where kind='housing_v1' order by seq").fetchall()
        trace=[]
        boundary_booking_ids=[]
        for seq,minute,payload in rows:
            e=json.loads(payload)["record"]
            if e["op"]=="boundary":
                trace.append([seq,minute,e["step"],e["paid_minor"],e["recipient"]])
                boundary_booking_ids.append(e["booking"])
        assert [r[2:] for r in trace]==[["arrive",12000,owner],["depart",345,guest]]
        assert boundary_booking_ids == res['event_refs'] * 2, 'settlement points to a different booking'
        assert len(rows)==7
    print(json.dumps(dict(seed=seed,actors=actors,off=off,conflict=no,initial=empty["revision"],
                         booking=res["event_refs"][0],events=len(rows),trace=trace,boundary_booking_ids=boundary_booking_ids),ensure_ascii=False))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--stock",required=True,type=Path)
    p.add_argument("--bin",required=True,type=Path)
    p.add_argument("seeds",type=int,nargs="+")
    args=p.parse_args()
    for seed in args.seeds:
        with tempfile.TemporaryDirectory(prefix="housing-cli-") as folder:
            route(seed,Path(folder))
