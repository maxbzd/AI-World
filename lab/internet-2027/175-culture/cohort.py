"""Replay stock / identical repeat / OFF / ON; retain raw per-world metrics, never just exit codes."""
import argparse, collections, hashlib, json, os, pathlib, sqlite3, subprocess, tempfile, time
def launch(bin, world, enabled, pieces):
    env=os.environ.copy()
    env.pop("AIWORLD_SOCIAL",None);env["AIWORLD_CULTURE"]="1" if enabled else "0"
    ms=rss=0
    for cmd in [["new","--db",world,"--seed",str(seed),"--residents","24"]]+[["run","--db",world,"--days",str(days),"--mind","mock","--parallel","0"] for days in pieces]:
        t=time.perf_counter()
        with subprocess.Popen([bin,*cmd],env=env,stdout=subprocess.DEVNULL) as child:
            _,status,usage=os.wait4(child.pid,0);child.returncode=os.waitstatus_to_exitcode(status)
            if child.returncode: raise subprocess.CalledProcessError(child.returncode,child.args)
            rss=max(rss,usage.ru_maxrss)
        ms+=1000*(time.perf_counter()-t)
    result=collections.Counter();tags=collections.Counter();source=hashlib.sha256()
    with sqlite3.connect(world) as db:
        for seq,t,k,p in db.execute("SELECT seq,t,kind,payload FROM events ORDER BY seq"):
            source.update(json.dumps([seq,t,k,p],separators=(",",":"),ensure_ascii=False).encode()+b"\n");result["events"]+=1
            for a in json.loads(p).get("actions",[]):
                if not a["ok"]: continue
                result["ok"]+=1;cmd=a["primitive"];result["meet_attempts"]+=cmd["kind"]=="meet"
                if cmd["kind"]=="meet":
                    result["attended"]+= any(d["type"]=="relation" and who==cmd["who"] and d["d"]>0 for who,d in a["effects"])
                if cmd["kind"]=="leisure":
                    result["leisure_minutes"]+=a["minutes"]
                mark=a.get("culture")
                if mark:
                    tags[mark["step"]]+=1
                    if mark["step"]=="adopt":
                        result["adopt_minutes"]+=a["minutes"]
                        result["adopt_cash"]+=sum(d["amount"] for _,d in a["effects"] if d["type"]=="cash")
        result["sqlite_bytes"]=os.path.getsize(world)
    return {"sha256":source.hexdigest(),"counts":dict(result),"tags":dict(tags),"elapsed_ms":round(ms,2),"peak_rss_kib":rss}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("stock");p.add_argument("candidate");p.add_argument("seeds",nargs="*",type=int,default=[175001,*range(175011,175017)])
    a=p.parse_args();bins=[os.path.abspath(x) for x in (a.stock,a.candidate)]
    for seed in a.seeds:
        with tempfile.TemporaryDirectory(prefix="culture175-") as tmp:
            modes=[("stock",0,False,[28]),("repeat",0,False,[28]),("off",1,False,[28]),("on",1,True,[28]),("resume",1,True,[14,14])]
            out={key:launch(bins[idx],str(pathlib.Path(tmp)/(key+".db")),on,days) for key,idx,on,days in modes}
            print(json.dumps({"seed":seed,**out},sort_keys=True),flush=True)
            assert out["stock"]["sha256"]==out["repeat"]["sha256"]==out["off"]["sha256"],"OFF changed journal"
            assert out["on"]["sha256"]==out["resume"]["sha256"],"reopen changed journal"
