"""Counterexamples from independent review on actual CLI. One synthetic worker, no forged SQL."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse,json
from check import Player,run,snap
a=argparse.ArgumentParser();a.add_argument("--game",required=True,type=Path);a.add_argument("--stock",required=True,type=Path);a.add_argument("--before",action="store_true");args=a.parse_args()
g,stock=args.game.resolve(),args.stock.resolve()
def setup(d,seed,cash):
    run(stock,"new","--db",d,"--seed",seed,"--residents",0)
    run(stock,"add-person","--db",d,"--name","Испытуемый симуляции","--sex","female","--age",34,"--invented","--profession","teacher","--cash",cash,"--mind","mock")
    return Player(g,d)
def turn(x):
    v=x.view(1);return x.send(dict(method="turn",scope=v["scope"],expected_revision=v["revision"],expected_minute=v["now_minute"]))
terms=dict(title="Мастерская",form="solo",service="count",price_minor=17)
with TemporaryDirectory() as t:
    t=Path(t);out={}
    x=setup(t/"home.db",150041,2.25)
    q=x.req(1,0,"start",**terms);p=x.send(q);start=p["product"];initial=snap(x.db)
    replay=x.send(q);out["recovered_product"]=replay.get("product");out["desired_product"]=start
    assert snap(x.db)==initial
    x.act(1,start,"close");later=x.act(1,0,"start",**terms)["product"]
    x.act(1,later,"work");x.act(1,later,"work")
    assert x.view(1)["cash_minor"]==75
    result=turn(x);after=x.view(1)
    out["selected_later_despite_first_closed"]=result.get("product")==later
    out["75_remaining_used_on_final_work"]=after["cash_minor"]==0 and after["agreements"][1]["work_minutes"]["1"]==90
    x=setup(t/"ready.db",150041,2.25);p=x.act(1,0,"start",**terms)["product"]
    for _ in range(3):x.act(1,p,"work")
    assert x.view(1)["cash_minor"]==0
    out["zero_cash_ready"]=turn(x)["accepted"] and x.view(1)["agreements"][0]["ready"]
    if not args.before:
        assert out["recovered_product"]==start and out["selected_later_despite_first_closed"] and out["75_remaining_used_on_final_work"] and out["zero_cash_ready"],out
        # Prove the opt-out suppresses a decision that really occurred in an identical control.
        case=None
        for s in range(150042,150074):
            u=setup(t/f"worker{s}.db",s,7)
            twin=t/f"worker-control{s}.db";run(g,"fork","--db",u.db,"--out",twin)
            if turn(Player(g,twin))["accepted"]:
                case=s;break
        assert case is not None
        old=u.view(1);u.act(1,0,"career",allow_founding=False)
        run(g,"run","--db",u.db,"--days",2,"--parallel",0,"--founding")
        v=u.view(1)
        assert not v["agreements"] and not v["allow_founding"] and v["companies_founded"]==old["companies_founded"]==0 and v["profession"]==old["profession"]=="teacher"
        u.act(1,0,"career",allow_founding=True);assert u.view(1)["allow_founding"]
        u.act(1,0,"start",**terms);assert u.view(1)["agreements"]
        out["employee_preference"]=dict(seed=case,eligible_control_started=True,after_restart_projects=0,profession=v["profession"],voluntary_reentry=True)
    print(json.dumps(out))

