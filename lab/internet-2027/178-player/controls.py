"""Optional quantitative baseline: same seed, enabled vs disabled host; complete public-event rows.
No world or browser fixtures. Use a local R6 engine and server, AIWORLD_MIND=mock.
"""
import argparse, contextlib, json, os, socket, sqlite3, subprocess, tempfile, time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

p=argparse.ArgumentParser()
for n in ("engine","server","out"):p.add_argument("--"+n,required=True,type=Path)
p.add_argument("--seed",type=int,default=17863);a=p.parse_args()
root=Path(__file__).resolve().parents[3];pack=root/"data/world/kyiv-2019";a.out.mkdir(parents=True,exist_ok=True)
def req(base,path,body=None):
    r=Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json'})
    try:
        with urlopen(r,timeout=60) as v:return v.status,json.loads(v.read())
    except HTTPError as v:return v.code,json.loads(v.read())
def rows(db):
    with sqlite3.connect(db) as c:return c.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq").fetchall()
def run(db,disabled):
    with socket.socket() as q:q.bind(('127.0.0.1',0));port=q.getsockname()[1]
    base=f"http://127.0.0.1:{port}";env={**os.environ,"AIWORLD_MIND":"mock"};env.pop("AIWORLD_DISABLE_PLAYER",None)
    if disabled:env["AIWORLD_DISABLE_PLAYER"]="1"
    with (a.out/"control-host.log").open("a") as log:
        proc=subprocess.Popen([str(a.server.resolve()),"--pack",str(pack),"--db",str(db),"--port",str(port)],env=env,stdout=log,stderr=log)
        try:
            for _ in range(150):
                try:
                    if req(base,"/api/world")[0]==200:break
                except (OSError,URLError):pass
                time.sleep(.1)
            else:raise RuntimeError("no host")
            original=rows(db);code,view=req(base,"/api/player");assert code==(404 if disabled else 200)
            tic=time.perf_counter()
            if not disabled:
                for m in ['player','god','observer']:assert req(base,"/api/player/mode",{"world_id":view["world_id"],"mode":m})[0]==200
            assert rows(db)==original
            assert req(base,"/api/run",{"days":2})[0]==200;elapsed=time.perf_counter()-tic
            rss=next((int(x.split()[1]) for x in Path(f"/proc/{proc.pid}/status").read_text().splitlines() if x.startswith("VmHWM:")),None)
            return {"enabled":not disabled,"rows_before":len(original),"rows_after":len(rows(db)),"run_seconds":round(elapsed,3),"peak_kib":rss,"role_switch_events":0}
        finally:proc.terminate();proc.wait(timeout=15)
with tempfile.TemporaryDirectory(prefix='control178-') as td:
    captures=[];reports=[]
    for i,disabled in enumerate([True,False]):
        db=Path(td)/f"world{i}.db";subprocess.run([str(a.engine.resolve()),"new","--pack",str(pack),"--db",str(db),"--seed",str(a.seed),"--residents","16"],check=True,stdout=subprocess.DEVNULL)
        reports.append(run(db,disabled));captures.append(rows(db))
    assert captures[0]==captures[1],"Observer control diverged from disabled R6"
    v={"seed":a.seed,"controls":reports,"entire_ordered_event_stream_equal":True};print(json.dumps(v));(a.out/'controls.json').write_text(json.dumps(v,indent=2))
