"""Old profiles, identical repeats, an intervention and an actual R6 Post.
Run at repository root with fresh scratch. No user saves. Only MockMind.
"""
import argparse, hashlib, json, os, pathlib, sqlite3, subprocess, tempfile
from statistics import median

def run(*args):
    return subprocess.check_output(args, text=True, env={**os.environ, "AIWORLD_SOCIAL":"OFF"})

def trace(db):
    c=sqlite3.connect(f"file:{db}?mode=ro",uri=True)
    try:
        sha=hashlib.sha256()
        marks=[]
        for n,t,kind,who,body in c.execute("select seq,t,kind,subject,payload from events order by seq"):
            raw=json.loads(body)
            if kind=="learn_v1":
                assert who is None and raw["type"]=="learn_v1"
                record=raw["record"]
                assert record["receipt"]["seq"]==n
                record["request"]["world_id"]="<file>"
                marks.append((n,t,kind))
                body=json.dumps(raw,sort_keys=True,ensure_ascii=False)
            sha.update(json.dumps([n,t,kind,who,body],ensure_ascii=False).encode()+b"\n")
        now=int(c.execute("select value from meta where key='now'").fetchone()[0])
        return dict(sha=sha.hexdigest(),events=n,now=now,lessons=marks)
    finally:
        c.close()

def study(seed,base,binpath,gap=4):
    with tempfile.TemporaryDirectory(prefix="learn134-") as td:
        p=pathlib.Path(td)
        original=p/"origin.db"
        run(base,"new","--db",original,"--seed",str(seed),"--residents","16")
        run(base,"run","--db",original,"--days","7")
        t0=trace(original)
        assert not t0["lessons"] and t0["now"]==10080
        off=[]
        for i,b in enumerate((base,binpath/"aiworld")):
            db=p/f"off{i}.db"
            run(b,"fork","--db",original,"--out",db)
            run(b,"run","--db",db,"--days","34")
            off.append(trace(db))
        assert off[0]==off[1], (seed,off)
        result=dict(seed=seed,old=t0,off=off[0],arms={})
        for arm in "ABC":
            repeat=[]
            for i in range(2):
                db=p/f"{arm}-{i}.db"
                rec=json.loads(run(binpath/"examples/learn134",original,db,arm,str(gap)))
                rec["trace"]=trace(db)
                assert rec["studied"]["now"] == rec["before"]["now"] + gap * 1440
                assert rec["seed"]==seed and rec["arm"]==arm
                assert rec["trace"]["now"]==rec["pre_task"]["now"]==rec["studied"]["now"]+30*1440
                assert len(rec["trace"]["lessons"])==sum(r["accepted"] for r in rec["attempts"])
                if arm=="A":
                    assert not rec["attempts"] and not rec["trace"]["lessons"]
                repeat.append(rec)
            remove={"tick_ms","rss_kib","total_ms"}
            assert [{k:v for k,v in r.items() if k not in remove} for r in repeat][0]=={k:v for k,v in repeat[1].items() if k not in remove}
            record=repeat[0]
            record["repeat_sha"]=repeat[1]["trace"]["sha"]
            record["repeat_metrics"]={k:repeat[1][k] for k in sorted(remove)}
            result["arms"][arm]=record
        assert len({r["actor"] for r in result["arms"].values()})==1
        assert len({json.dumps(r["before"],sort_keys=True) for r in result["arms"].values()})==1
        assert trace(original)==t0
        return result

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("base",type=pathlib.Path)
    parser.add_argument("binpath",type=pathlib.Path)
    parser.add_argument("stage",choices=["pilot","holdout","day"])
    a=parser.parse_args()
    seeds={"pilot":range(13401,13404), "holdout":range(13431,13439), "day":range(13461,13464)}[a.stage]
    for seed in seeds:
        print(json.dumps(study(seed,a.base.resolve(),a.binpath.resolve(),1 if a.stage=="day" else 4),ensure_ascii=False,sort_keys=True),flush=True)
