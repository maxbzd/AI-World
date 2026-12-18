"""Run the pinned #218/239/240 witnesses on temporary worlds, never on a player's DB."""
import argparse, contextlib, hashlib, io, json, os, sqlite3, subprocess, sys, tempfile
from pathlib import Path

L = Path(__file__).resolve().parent
PIN = json.loads((L/"fix-lock.json").read_text())
def require(v,label):
    if not v: raise ValueError(label)
def source(root,sha,path):
    return subprocess.check_output(["git","-C",root,"show",sha+":"+path])
def load(root,sha,rel,name):
    fake=root/rel
    return compile(source(root,sha,rel),str(fake),"exec"),{"__file__":str(fake),"__name__":name}
def check(root, probe, game, base):
    if not __debug__: raise ValueError("do not disable assertions")
    a=Path(root).resolve(); probe=Path(probe).resolve(); game=Path(game).resolve()
    src=PIN["inputs"]
    with tempfile.TemporaryDirectory(prefix="243-controls-") as tmp:
        d=Path(tmp); (d/"base").symlink_to(a,target_is_directory=True)
        code,ns=load(a,src["240"]["sha"],"lab/mind-first-run/240/verify.py","pinned_240")
        exec(code,ns)
        direct=ns["direct"](d,probe,probe,reader_tree="base")
        require(direct["buyer_seller_delta"]==[-12345,12345],"buyer/seller cents")
        db=d/"liquidation.db"
        def call(mode,body=None):
            r=subprocess.check_output([probe,a/"data/world/kyiv-2019",db,mode],input=json.dumps(body).encode())
            return json.loads(r)
        call("init")
        script=json.loads((L/"fixtures/commands.json").read_text())
        for row in script[:8]: last=call("step",row)
        firm=last["firms"][0]["cash"]; end=call("step",script[8]); repeated=call("step",script[9])
        differences=[end["people"][i]["cash"]-last["people"][i]["cash"] for i in (0,1)]
        require(differences==([1668518,556173] if base else [1668518,556172]),"closure distribution")
        require(firm==2224690 and end["firms"][0]["cash"]==0 and end["people"]==repeated["people"] and end["firms"]==repeated["firms"],"closure and repeated close")
        with sqlite3.connect(db) as con:
            seq=con.execute("select seq from events where kind='action_resolved' order by seq desc limit 2").fetchall()
        rel="lab/mind-first-run/239/"+("before.py" if base else "verify.py")
        script,scope=load(a,src["239"]["sha"],rel,"__main__")
        with contextlib.redirect_stdout(io.StringIO()) as f:
            old=sys.argv; sys.argv=[rel, str(probe)] if base else [rel,str(game),str(probe)]
            try: exec(script,scope)
            finally: sys.argv=old
        return {"direct":direct,"closure":{"cash":firm,"payouts":differences,"excess":sum(differences)-firm,"seq_and_repeat":[x[0] for x in reversed(seq)]},"ordinary":json.loads(f.getvalue())}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--base",action="store_true");p.add_argument("root");p.add_argument("probe");p.add_argument("game")
    a=p.parse_args(); print(json.dumps(check(a.root,a.probe,a.game,a.base),ensure_ascii=False,indent=2))
