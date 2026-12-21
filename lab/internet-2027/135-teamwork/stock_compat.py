"""Paired real stock-Sim continuation after #135 writes. Only fresh synthetic worlds."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile

arg=argparse.ArgumentParser();arg.add_argument("stock",type=Path);arg.add_argument("teamwork",type=Path);arg.add_argument("--seed",type=int,default=135001)
o=arg.parse_args();stock=o.stock.resolve();team=o.teamwork.resolve()
def read(file,sql):
    with sqlite3.connect(file) as c:return list(c.execute(sql))
def digest(file):
    rows=read(file,"select seq,t,kind,subject,payload from events order by seq")
    return len(rows),hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def invoke(file,request):
    return json.loads(subprocess.check_output([team,file],text=True,input=json.dumps(request)))
def view(f,a):return invoke(f,{"method":"view","actor":a})
def write(f,a,k,op):
    s=view(f,a)
    return invoke(f,{"method":"act","scope":s["scope"],"rev":s["rev"],"world_rev":s["world_rev"],"key":k,"actor":a,"op":op})["seq"]
def run(*args):
    subprocess.run([stock,*map(str,args)],check=True,stdout=subprocess.DEVNULL)
with tempfile.TemporaryDirectory(prefix="135-stock-") as d:
    files=[Path(d)/x for x in ["control.db","treatment.db"]];c,t=files
    for file in files:
        run("new","--db",file,"--seed",o.seed,"--residents",20)
        run("run","--db",file,"--days",7,"--mind","mock","--parallel",0)
    assert digest(c)==digest(t);base=digest(c)
    prior=view(t,0);assert not prior["enabled"] and prior["rev"]==0
    assert not read(t,"select name from sqlite_master where name='teamwork_135'")
    a,b=(x["id"] for x in prior["residents"][:2])
    write(t,0,"enable",{"type":"enable"});sp=write(t,a,"create",{"type":"create","title":"Проверка старой версии"})
    doc=write(t,a,"document",{"type":"document","space":sp,"title":"План","text":"Синтетический исходник"})
    assert not view(t,b)["spaces"];assert digest(c)==digest(t)==base
    for file in files:run("run","--db",file,"--days",1,"--mind","mock","--parallel",0)
    assert digest(c)==digest(t) and digest(t)[0]>base[0]
    after=view(t,a);assert len(after["spaces"][0]["docs"][str(doc)]["versions"])==1
    assert not read(c,"select name from sqlite_master where name='teamwork_135'")
    print(json.dumps({"seed":o.seed,"baseline_events":base[0],"baseline_digest":base[1],
        "day_8_events":digest(c)[0],"day_8_digest":digest(c)[1],"paired_results_identical":True,
        "old_binary_opens_and_advances_modified_world":True,"reopened_private_receipts":after["rev"]},indent=2))
