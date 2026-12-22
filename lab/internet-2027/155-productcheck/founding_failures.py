"""Short native controls for second independent review; no simulated days required for co-op."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from productcheck import need
from run import cli, manual
from receipt_failures import copy_snapshot


def cooperative(stock, game, db, seed, founder, member):
    cli(stock,"new","--db",db,"--residents",32,"--seed",seed)
    def action(actor, product, kind, **args):
        def call(q):
            return json.loads(cli(game,"founding","--db",db,"--json",json.dumps(q)))
        view=call({"method":"view","actor":actor})
        return call(dict(method="act",actor=actor,product=product,scope=view["scope"],
                         expected_revision=view["revision"],expected_minute=view["now_minute"],
                         request_id=f'155-replay:{view["revision"]}:{actor}:{kind}',op=dict(kind=kind,**args)))
    pid=action(founder,0,"start",form="cooperative",service="count",price_minor=101,title="Учебная студия")["product"]
    action(founder,pid,"invite",resident=member,bps=3333,duty="build");action(member,pid,"accept")
    action(founder,pid,"work");action(founder,pid,"work");action(member,pid,"work")
    action(founder,pid,"nominate",resident=member)
    take=action(member,pid,"take_lead")["seq"];ready=action(member,pid,"ready")["seq"]
    career=action(member,0,"career",allow_founding=False)["seq"]
    resume=action(member,0,"career",allow_founding=True)["seq"]
    need(ready==take+1 and career==ready+1 and resume==career+1,"expected adjacent issued receipts")
    return pid,(take,ready,career,resume)


def check(stock,game,seed):
    with tempfile.TemporaryDirectory(prefix="155-full-native-") as td:
        td=Path(td);source=td/"solo.db";coop=td/"coop.db"
        assigned=manual(stock,game,seed,inspect_copy=lambda f:copy_snapshot(f,source))
        def snapshot(db):return hashlib.sha256(db.read_bytes()).hexdigest()
        def command(database, *, supplied=True):
            args=[sys.executable,str(Path(__file__).with_name("productcheck.py")),str(database)]
            if supplied:args+=["--game-bin",str(game)]
            return subprocess.run(args,capture_output=True,text=True,timeout=120)
        pos=command(source);need(pos.returncode==0,pos.stderr)
        p=next(p for p in json.loads(pos.stdout)["projects"] if p["buyers"])
        pid,order=cooperative(stock,game,coop,seed,p["founder"],p["buyers"][0])
        coop_pos=command(coop);need(coop_pos.returncode==0,coop_pos.stderr)
        need(json.loads(coop_pos.stdout)["projects"][0]["ready_seq"]==order[1],"positive co-op lost readiness")
        before=[snapshot(x) for x in (source,coop)]
        missing=command(source,supplied=False)
        need(missing.returncode==2 and not missing.stdout and "require --game-bin" in missing.stderr,"unverified save counted")
        def terms(c,update):
            need(c.execute("UPDATE founding_150_data SET op="+update+" WHERE seq=?",(p["id"],)).rowcount==1,"bad test mutation")
        def reorder(c,resume):
            # All three are real receipts. Change only their order: career(false)
            # cancels nomination BEFORE take_lead; ready must never be credited.
            for table,cols in [("events","t,kind,subject,payload"),("founding_150_data","request,product,op")]:
                rows=[c.execute(f"SELECT {cols} FROM {table} WHERE seq=?",(i,)).fetchone() for i in order]
                # Free request IDs first in case of a uniqueness constraint.
                if table=="founding_150_data":
                    for i in order:c.execute("UPDATE founding_150_data SET request=? WHERE seq=?",(f"temp:{i}",i))
                update=",".join(k+"=?" for k in cols.split(","))
                index=(2,3,0,1) if resume else (2,0,1,3)
                for i,row in zip(order,[rows[j] for j in index]):
                    need(c.execute(f"UPDATE {table} SET {update} WHERE seq=?",(*row,i)).rowcount==1,"cannot reorder")
        cases=[]
        for name,original,edit,reason in [
            ("company_without_studio",source,lambda c:terms(c,"json_set(op,'$.form','company','$.company',NULL)"),"choose an existing studio"),
            ("empty_product_title",source,lambda c:terms(c,"json_set(op,'$.title','')"),"invalid terms"),
            ("opt_out_before_take_lead_and_release",coop,lambda c:reorder(c,False),"employee-only preference"),
            ("opt_in_does_not_restore_revoked_nomination",coop,lambda c:reorder(c,True),"handover unavailable")]:
            db=td/(name+".db");copy_snapshot(original,db)
            with closing(sqlite3.connect(db)) as c:edit(c);c.commit()
            probe=command(db)
            need(probe.returncode==2 and not probe.stdout and "native founding replay rejected" in probe.stderr
                 and reason in probe.stderr,f"{name}: unexpected audit {probe.returncode}: {probe.stderr}")
            host=subprocess.run([str(game),"report","--db",str(db),"--sample","0"],capture_output=True,text=True,timeout=120)
            need(host.returncode!=0 and reason in host.stderr,"standalone host disagrees")
            cases.append({"mutation":name,"reason":reason,"audit_exit":probe.returncode,"native_report_exit":host.returncode})
        need(before==[snapshot(x) for x in (source,coop)],"original changed")
        need(command(source).stdout==pos.stdout and command(coop).stdout==coop_pos.stdout,"original acceptance changed")
        with game.open("rb") as f:host_sha=hashlib.file_digest(f,"sha256").hexdigest()
        return {"seed":seed,"native_host_sha256":host_sha,"observed_solo":{"start":p["id"],"ready":p["ready_seq"],
                "buyer":p["buyers"],"purchase_seq":assigned["purchase_seq"]},"cooperative_control":{"start":pid,
                "take_lead_ready_opt_out_opt_in":list(order)},"missing_verifier":"NOT VERIFIED (exit 2, no metrics)",
                "mutations":cases,"both_positive_controls_byte_unchanged":True}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for opt in ("stock","game"):parser.add_argument("--"+opt,type=Path,required=True)
    parser.add_argument("--seed",type=int,default=155031)
    args=parser.parse_args()
    print(json.dumps(check(args.stock.resolve(),args.game.resolve(),args.seed),ensure_ascii=False,indent=2))
