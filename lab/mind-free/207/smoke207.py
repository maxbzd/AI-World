"""Tokenless parser for pinned #202 smoke outputs (not a launch authorization)."""
import argparse
from collections import Counter
import csv
import hashlib
import io
import json
import math
import re
from pathlib import Path

def check(test,msg):
    if not test: raise ValueError(msg)

def validate(report,summary,run_id,hashes):
    for name,data in (("report.json",report),("summary.csv",summary)):
        check(0<len(data)<=4*1024*1024 and hashlib.sha256(data).hexdigest()==hashes[name],"output SHA/size")
    def pairs(items):
        d=dict(items);check(len(items)==len(d),"duplicate JSON key");return d
    def bad(x):raise ValueError("non-finite")
    r=json.loads(report,object_pairs_hook=pairs,parse_constant=bad)
    check(re.fullmatch("[a-zA-Z0-9_-]{1,64}",run_id) and r["run_id"]==run_id,"wrong run")
    check(type(r["schema_version"]) is int and r["schema_version"]==1 and r["mode"]=="smoke" and
          r["state"]=="smoke_complete" and r["model_revision"]=="fixture-rules-v1","not completed rules smoke")
    check(all(type(r[k]) is int and r[k]==0 for k in ["paid_calls","real_model_calls","cloud_submissions"]),
          "not offline smoke")
    check(hashlib.sha256(summary).hexdigest()==r["summary_sha256"],"report/summary mismatch")
    rows=r["rows"];check(isinstance(rows,list) and type(r["planned_rows"]) is int and
                           0<len(rows)==r["planned_rows"]<=10000,"missing or excess rows")
    counts=Counter();seen=set()
    for x in rows:
        check(x["method"]=="rules" and x["model_revision"]==r["model_revision"] and x["status"]=="ok"
              and type(x["seed"]) is int and isinstance(x["case_id"],str) and
              0<len(x["case_id"])<=160 and type(x["latency_ms"]) in (int,float)
              and math.isfinite(x["latency_ms"]) and x["latency_ms"]>=0,"unexpected row")
        key=(x["case_id"],x["seed"])
        check(key not in seen,"duplicate attempt")
        seen.add(key);counts[(x["method"],x["status"])]+=1
    lines=list(csv.reader(io.StringIO(summary.decode("utf-8"))))
    check(lines==[["method","status","count"],["rules","ok",str(len(rows))]],"CSV counts")
    return {"mode":"smoke","state":"smoke_complete","rules_rows":len(rows),"external_calls":0,
            "quality":"not measured","launch_authorization":False}

def read(path):
    check(path.is_file() and not path.is_symlink(),"missing regular file")
    with path.open("rb") as f: x=f.read(4*1024*1024+1)
    check(len(x)<=4*1024*1024,"size limit");return x

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("folder","run_id","report_sha256","summary_sha256"):p.add_argument(name)
    a=p.parse_args();folder=Path(a.folder)
    try:
        print(json.dumps(validate(read(folder/"report.json"),read(folder/"summary.csv"),a.run_id,
              {"report.json":a.report_sha256,"summary.csv":a.summary_sha256}),sort_keys=True))
    except (ValueError,KeyError,IndexError,TypeError,OSError) as e:p.exit(2,f"refused: {e}\n")
