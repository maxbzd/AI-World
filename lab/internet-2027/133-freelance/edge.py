"""Second review. New, directed CLI cases on the already disclosed pilot."""
from pathlib import Path
import json, os, sqlite3, subprocess, sys, tempfile

BIN = Path(sys.argv[1]).resolve()
CORE, BOARD, CLOCK = BIN/"aiworld", BIN/"aiworld-freelance", BIN/"examples/freelance_clock"
ENV = {k:v for k,v in os.environ.items() if not k.startswith("AIWORLD_")}
B, W, S = 14, 10, 1


def run(exe, *args, req=None, reason=None):
    env = dict(ENV)
    if req is not None and reason != "disabled":
        env["AIWORLD_FREELANCE"]="1"
    p = subprocess.run([exe,*map(str,args)],input=json.dumps(req),text=True,
                       capture_output=True,env=env)
    if p.returncode != int(reason is not None):
        raise RuntimeError((exe.name,args,p.stdout,p.stderr))
    if exe != BOARD:
        return
    v=json.loads(p.stdout)
    if reason is not None:
        assert not v["accepted"] and v["reason"]==reason,v
    return v


def view(id, *args):
    return run(BOARD,"--db",db,"--actor",id,*args)


def prepare(actor, op, **fields):
    v=view(actor)
    return dict(actor=actor,world_id=v["world_id"],request_id=f"edge.{v['revision']+1}",
                expected_revision=v["revision"],expected_minute=v["now_minute"],
                expected_state=v["state"],action=dict(op=op,**fields))


def send(req,reason=None):
    return run(BOARD,"--db",db,"--actor",req["actor"],"--god",req=req,reason=reason)


def balances():
    return [view(id)["cash_minor"] for id in [B,W,S]]


with tempfile.TemporaryDirectory(prefix="edge133-") as root:
    db = Path(root)/"copy.db"
    run(CORE,"new","--db",db,"--residents",16,"--seed",133001)
    run(CLOCK,db,1200)
    terms=dict(brief=dict(reserve_uah=5400,split="double_first",min_skill=0),
               price_minor=9877,days=3,service=S)
    opening=prepare(B,"open",terms=terms)
    send(opening,"disabled")
    # Replace even the same logical save at the very same pathname.
    # No writers are running; use SQLite backup, never copy an open WAL.
    other=db.with_name("replacement.db")
    source,dest=sqlite3.connect(db),sqlite3.connect(other)
    source.backup(dest)
    source.close()
    dest.close()
    other.replace(db)
    send(opening,"wrong_session")
    assert view(B)["orders"]==[]
    order=send(prepare(B,"open",terms=terms))["revision"]
    send(prepare(W,"offer",order=order,price_minor=9877))
    send(prepare(B,"select",order=order,worker=W))
    send(prepare(W,"outline",order=order,weights=[2,1,1,1]))
    run(CLOCK,db,1230)
    advance=send(prepare(B,"approve",order=order,advance=True))["transfer"]
    assert (advance["gross_minor"],advance["fee_minor"])==(2469,0)
    send(prepare(W,"dispute",order=order),"wrong_role_stage_or_deadline")
    run(CLOCK,db,1200+3*1440)
    send(prepare(W,"submit",order=order,for_order=order,weekly_uah=[2160,1080,1080,1080]),
         "wrong_role_stage_or_deadline")
    send(prepare(W,"dispute",order=order))
    before=balances()
    resolve=prepare(B,"resolve",order=order)
    out=send(resolve)
    after=balances()
    assert [y-x for x,y in zip(before,after)]==[-2469,2331,138]
    assert send(resolve)["reason"]=="already_recorded"
    assert after==balances()
    ids=[send(prepare(B,"open",terms=terms))["revision"] for _ in range(33)]
    page=view(B)["orders"]
    rest=view(B,"--before",page[-1]["id"])["orders"]
    assert len(page)==32 and len(rest)==2
    assert [r["id"] for r in page+rest]==ids[::-1]+[order]
    service_ids=[r["id"] for r in view(S,"--before",page[-1]["id"])["orders"]]
    assert service_ids==ids[:1]
    assert after==balances()
    print(json.dumps(dict(seed=133001,order=order,close=out["revision"],price=9877,
                     advance=advance,remaining=out["transfer"],before=before,after=after,
                     pages=[len(page),len(rest)],operator_private_orders=service_ids.count(order))))
