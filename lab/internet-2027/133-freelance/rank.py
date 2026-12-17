"""Post-hoc diagnostic, separate from the frozen sample: can a verified
review reverse a tie? Uses campaign.py's CLI flags and R6 process adapter.
"""
from pathlib import Path
import json
import tempfile
from campaign import args, BASE, Route, call, backup, START, DAY, PRICE

buyer, first, second, service = 14, 10, 12, 1
terms=dict(brief=dict(reserve_uah=1000, split="double_first", min_skill=0),
           price_minor=PRICE, days=10, service=service)


def contest(x):
    key=x.act(buyer,"open",terms=terms)
    for worker in (first,second):
        x.act(worker,"offer",order=key,price_minor=PRICE)
    return key, x.view(buyer)["orders"][0]["candidates"]


with tempfile.TemporaryDirectory(prefix="rank133-") as root:
    original=Path(root)/"paid.db"
    call(BASE,"new","--db",original,"--residents",16,"--seed",133001)
    x=Route(original)
    x.advance(START)
    order,bids=contest(x)
    assert bids[0]["worker"]==first and bids[0]["score"]==bids[1]["score"]
    x.act(buyer,"select",order=order,worker=second)
    x.act(second,"outline",order=order,weights=[2,1,1,1])
    x.advance(START+30)
    x.act(buyer,"approve",order=order,advance=False)
    x.advance(START+DAY)
    x.act(second,"submit",order=order,for_order=order,weekly_uah=[400,200,200,200])
    x.advance(START+DAY+45)
    x.money(buyer,"accept",order,[buyer,second,service],PRICE,345)
    result={"seed":133001,"before":bids,"payment":x.trace[-1]}
    for branch in ("without_review","five_stars"):
        p=Path(root)/(branch+".db")
        backup(original,p)
        x=Route(p)
        if branch=="five_stars":
            x.act(buyer,"review",order=order,stars=5)
        for day in range(2,7):
            t=START+DAY*day
            x.advance(t)
            if all(x.view(w)["free_now"] for w in (first,second)):
                break
        _,cards=contest(x)
        result[branch]=dict(minute=t,bids=cards,cash=x.balances([buyer,first,second,service]))
    a,b=result["without_review"],result["five_stars"]
    assert a["minute"]==b["minute"] and a["cash"]==b["cash"]
    assert [(v["worker"],v["skill"],v["price_minor"]) for v in sorted(
        a["bids"],key=lambda v:v["worker"])]==[(v["worker"],v["skill"],v["price_minor"])
        for v in sorted(b["bids"],key=lambda v:v["worker"])]
    args.output.write_text(json.dumps(result,indent=2)+"\n")
    print("Control and review top:",a["bids"][0]["worker"],b["bids"][0]["worker"])
