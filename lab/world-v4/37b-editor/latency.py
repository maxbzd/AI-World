"""Measure the literal route itself, not inference or browser drawing."""
import argparse
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from experiment import corpus,dump,request,send,studio

SCOPES={"age","name","cash","wage","portrait.appearance.height_cm"}

def summary(rows):
    for label in ("E","X"):
        elapsed=[r["us"] for r in rows if r["id"][0]==label]
        assert len(elapsed)==(51 if label=="E" else 24)
        print(label,"n",len(elapsed),"p50/p95 µs",median(elapsed),sorted(elapsed)[ceil(.95*len(elapsed))-1])

def measure(exe):
    rows=[]
    keys=[k for k,v in corpus().items() if k.startswith("X") or
          (k.startswith("E") and v["scope"] in SCOPES)]
    with studio(exe) as app:
        for iteration in range(3):
            for k in (keys if iteration%2==0 else reversed(keys)):
                case=corpus()[k]
                path,params=request(app,case,"C")
                if case["scope"]:
                    params.pop("model_id")
                start=perf_counter_ns()
                status,result=send(app,path,params,lambda _:None)
                elapsed=(perf_counter_ns()-start)//1000
                assert not app.model.sent
                if k.startswith("E"):
                    assert status==200 and result["changes"]==case["expected"]
                else:
                    assert (case["scope"] and status==422) or (not case["scope"] and status==200 and result["person"] is None)
                rows.append(dict(id=k,series=iteration+1,status=status,us=elapsed))
    return rows

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("exe",type=Path)
    p.add_argument("--save",type=Path)
    a=p.parse_args()
    rows=measure(a.exe)
    summary(rows)
    if a.save:
        with a.save.open("x",encoding="utf8") as fp:
            for r in rows:
                print(dump(r),file=fp)
