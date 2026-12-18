"""Exercise separate pinned #146 owner executable, ordinary R6 clock and all 8 wallets.
Not a joint desktop application. No inserted journal rows, real payments or logins.
Usage: python3 subscriptions.py BINDIR PACK OUTPUT SEED [SEED...]
"""
import argparse, json, os, sqlite3, subprocess, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"scripts"))
from tradecheck import inspect

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("bindir",type=Path);p.add_argument("pack",type=Path);p.add_argument("out",type=Path)
    p.add_argument("seeds",type=int,nargs="+");a=p.parse_args()
    a.out.mkdir(exist_ok=False,parents=True)
    for seed in a.seeds:
        db=a.out/f"{seed}.db"
        def cmd(binary,*args,stdin=None,ok=True):
            r=subprocess.run([str((a.bindir/binary).resolve()),*map(str,args)],input=None if stdin is None else json.dumps(stdin),
                env={**os.environ,"AIWORLD_SUBSCRIPTIONS":"1","AIWORLD_SOCIAL":"OFF"},capture_output=True,text=True)
            if (r.returncode==0)!=ok:raise ValueError((r.stderr,r.stdout))
            return r.stdout
        cmd("aiworld","new","--pack",a.pack,"--seed",seed,"--residents",8,"--db",db)
        def view(i):return json.loads(cmd("subscriptions","--db",db,"--pack",a.pack,"--actor",i))
        def submit(r,ok=True):
            return cmd("subscriptions","--db",db,"--pack",a.pack,"--actor",r["actor"],"--apply",stdin=r,ok=ok)
        def make(i,k,q=0,**kwargs):
            v=view(i);return dict(world_id=v["world_id"],request_id="new147-"+str(v["revision"]),actor=i,
                expected_minute=v["minute"],expected_revision=v["revision"],quote_minor=q,action=dict(kind=k,**kwargs))
        def wallets():return [view(i)["wallet_minor"] for i in range(1,9)]
        seller,buyer=1,2;price=199+(seed%13)
        offer=json.loads(submit(make(seller,"offer",service="club",single_minor=price,family_minor=price+53,trial_days=1)))["event_ref"]
        start=json.loads(submit(make(buyer,"start",offer=offer,tier="single")));sub=start["event_ref"];due=start["through"]
        initial=wallets();submit(make(buyer,"next",price,subscription=sub,due=due,tier="single"))
        if wallets()!=initial:raise ValueError("mere promise moved money")
        submit(make(buyer,"renew",price,subscription=sub,due=due),ok=False)
        cmd("aiworld","run","--db",db,"--pack",a.pack,"--days",1,"--mind","mock")
        before=wallets(); req=make(buyer,"renew",price,subscription=sub,due=due)
        y=json.loads(submit(req)); again=json.loads(submit(req)); after=wallets()
        if not again["replayed"] or again["event_ref"]!=y["event_ref"]:raise ValueError("repeat receipt")
        if [b-a for a,b in zip(before,after)]!=[price,-price,0,0,0,0,0,0]:raise ValueError("unbalanced wallets")
        # SQLite backup includes committed WAL; the auditor consumes sealed copies only.
        export=a.out/f"{seed}-sealed.db"
        with sqlite3.connect(db) as src, sqlite3.connect(export) as dst:src.backup(dst)
        audit=inspect(export)
        if audit["failures"] or audit["transfer_edges"]!=[[y["event_ref"],y["event_ref"],"resident:2","resident:1",price]]:
            raise ValueError(audit)
        print(json.dumps(dict(seed=seed,seq=y["event_ref"],wallets_checked=len(before),delta=[b-a for a,b in zip(before,after)],
            consent_is_not_money=True,same_receipt_after_retry=True,world=audit["world_scope"],rows=audit["rows"],separate_module=True)),flush=True)
if __name__=="__main__":main()
