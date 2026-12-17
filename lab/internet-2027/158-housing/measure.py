"""Linux: run both R6 binaries with identical pack, profiles and mock mind."""
import argparse
import hashlib
import json
import pathlib
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path

def run(cmd):
    """Sample VmRSS for the entire process, including startup and reopens."""
    peak=0
    with tempfile.TemporaryFile() as output:
        proc=subprocess.Popen(cmd, stdout=output)
        while proc.poll() is None:
            try:
                for line in Path(f"/proc/{proc.pid}/status").read_text().splitlines():
                    if line.startswith("VmHWM:"):
                        peak=max(peak,int(line.split()[1]))
            except (FileNotFoundError,ProcessLookupError):
                pass
            time.sleep(.01)
        if proc.returncode: raise RuntimeError(cmd)
        output.seek(0)
        return output.read().decode(),peak

def history(path):
    h=hashlib.sha256()
    with sqlite3.connect(f"file:{path}?mode=ro",uri=True) as db:
        rows=db.execute("select seq,t,kind,subject,payload from events order by seq").fetchall()
        meets=0
        for seq,t,kind,subject,payload in rows:
            if kind=="housing_v1":
                j=json.loads(payload)
                if j["record"]["op"]=="order":
                    j["record"]["request"]["world_id"]="<file>"
                payload=json.dumps(j,sort_keys=True)
            if kind=="action_resolved":
                for action in json.loads(payload)["actions"]:
                    if action["ok"] and action["primitive"]["kind"]=="meet": meets+=1
            h.update(json.dumps([seq,t,kind,subject,payload]).encode()+b"\n")
        assert db.execute("pragma integrity_check").fetchone()==("ok",)
        return dict(rows=len(rows),sha256=h.hexdigest(),meets=meets,
                    bytes=path.stat().st_size,now=int(db.execute("select value from meta where key='now'").fetchone()[0]))

def compare(seed,args):
    with tempfile.TemporaryDirectory(prefix="housing158-") as folder:
        root=Path(folder)
        old=root/"base.db"
        off={}
        for label,exe in [("base",args.stock),("off",args.bin/"aiworld")]:
            path=root/f"{label}.db"
            run([exe,"new","--db",path,"--seed",str(seed),"--residents","16"])
            run([exe,"run","--db",path,"--days","7","--mind","mock"])
            off[label]=history(path)
        assert off["base"]==off["off"],off
        result={"seed":seed,"off":off["base"]}
        for name in ["control","visit","repeat","move"]:
            path=root/f"{name}.db"
            mode=name if name!="repeat" else "visit"
            raw,peak=run([args.bin/"examples/housing158_lab",old,path,mode])
            data=json.loads(raw)
            data["peak_kib"]=peak
            data.update(history(path))
            result[name]=data
        assert result["visit"]["sha256"]==result["repeat"]["sha256"]
        assert result["visit"]["snapshots"]==result["repeat"]["snapshots"]
        assert result["control"]["before"]==result["visit"]["before"]==result["move"]["before"]
        assert history(old)==off["base"]
        return result

def controls():
    # Different platforms, one property. Cover disjoint, nested,
    # partially overlapping and meeting intervals with the same oracle.
    cases=miss=blocked=both=0
    for a in range(6):
        for b in range(a+1,7):
            for x in range(6):
                for y in range(x+1,7):
                    cases+=1
                    conflict=bool(set(range(a,b))&set(range(x,y)))
                    miss+=conflict  # platform partition never sees the other site
                    blocked+=not conflict  # one occupied flag blocks everything
                    both+=(a<y and x<b)!=conflict
    return {"n":cases,"site_only_missed":miss,"flag_overblocked":blocked,"interval_errors":both}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--stock",type=pathlib.Path,required=True)
    p.add_argument("--bin",type=pathlib.Path,required=True)
    p.add_argument("seeds",type=int,nargs="+")
    args=p.parse_args()
    print(json.dumps({"stock_sha256":hashlib.sha256(args.stock.read_bytes()).hexdigest(),"controls":controls()}),flush=True)
    for seed in args.seeds:
        print(json.dumps(compare(seed,args),ensure_ascii=False),flush=True)
