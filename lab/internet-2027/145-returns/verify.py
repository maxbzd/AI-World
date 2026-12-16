"""Separate reader for #147. No Rust game logic, no writes to saves."""
import copy
import json
from pathlib import Path
import statistics
import sys

MODES = {"cancel", "partial", "exchange", "reserved", "denial", "timeout", "appeal", "withdraw"}
TARGET = {"cancel": 17345, "partial": 3457, "appeal": 5000}
LAB = Path(__file__).resolve().parent
if not __debug__:
    raise RuntimeError("Run without -O: validation requires assertions")


def load(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def check(r):
    mode = r["mode"]
    assert mode in MODES and r["world_id"] == f"sim145.{r['seed']}.{mode}"
    tx = r["payment"]
    trace = r["trace"]
    steps = r["history"]
    assert len(steps) >= 2 and trace
    indices = [e[0] for e in trace]
    assert indices == sorted(set(indices))
    tags = {e[0]: e[2] for e in trace}
    assert tags[r["lot"]] == "stores" and tags[r["order"]] == "checkout"
    payments = [e for e in trace if e[2] == "payment"]
    delivery = [e for e in trace if e[2] == "delivery"]
    rows = [e for e in trace if e[2] == "returns"]
    assert steps[0]["role"] == "buyer" and steps[0]["stage"] == "waiting"
    assert delivery[-1][0] == r["delivery_seq"] < rows[0][0]
    assert delivery[-1][3]["action"] == ("cancel" if mode == "cancel" else "receive")
    assert all(e[3]["source_refs"][:2] == [r["order"],tx] for e in delivery)
    assert sum(e[3]["action"] == "receive" for e in delivery) == r["received"]
    assert r["received"] == int(mode != "cancel")
    assert r["placed"] == (2 if mode in {"exchange","reserved"} else 1)
    assert r["quarantined"] == int(mode == "exchange")
    assert r["reserved"] == int(mode == "reserved")
    assert r["remaining"] == r["available"] + r["reserved"]
    assert r["placed"] == r["available"] + r["reserved"] + r["received"] + r["quarantined"]
    assert len(rows) == len(steps)
    for i, (row, s) in enumerate(zip(rows,steps)):
        assert row[:2] == [s["seq"],s["at_minute"]]
        assert row[3] == {"stage": s["stage"], "source_refs": s["source_refs"]}
        refs = [r["order"],tx,r["delivery_seq"]]
        if i:
            refs.append(steps[i-1]["seq"])
        if s["stage"] in ({"proposed":"replace"},"replaced"):
            refs.append(r["lot"])
        if s["action"] == "reconcile":
            refs.append(r["refund_seq"])
        assert refs == s["source_refs"]
        assert all(k in tags and k < s["seq"] for k in refs)
        a = s["action"]
        if a in ("decide","reconsider"):
            assert s["role"] == "support"
        if isinstance(a,dict) and "answer" in a:
            assert s["role"] == "seller"
    target = TARGET.get(mode,0)
    assert len(payments) == 1 + bool(target)
    assert payments[0][0] == tx and payments[0][3]["status"] == "settled"
    fee = 345 * target // 17345
    moves = [[-17345,17000,345]]
    if target:
        moves.append([target,-target+fee,-fee])
        assert steps[-2]["stage"] == {"due":target}
        seq = payments[-1][0]
        assert steps[-2]["seq"] < seq < steps[-1]["seq"]
        assert seq == r["refund_seq"]
        assert payments[-1][3]["status"] == ("refunded" if mode=="cancel" else "partially_refunded")
        assert steps[-1]["stage"] == {"paid":{"transaction_id":tx,"refund_seq":seq,"total_minor":target}}
    else:
        assert r["refund_seq"] is None
        assert steps[-1]["stage"] == ("replaced" if mode=="exchange" else "withdrawn"
                                      if mode in {"withdraw","reserved"} else "final_denial")
    assert r["wait_minutes"] == (60 if mode == "timeout" else 0)
    if mode == "timeout":
        assert steps[1]["action"] == "escalate"
        assert steps[1]["at_minute"] - steps[0]["at_minute"] == 60
    if mode == "appeal":
        assert r["late"] and steps[-2]["action"] == "reconsider"
        assert steps[-2]["finding"] == "late" and steps[-4]["finding"] == "delivered"
    cash = r["before"]
    for i,(row,delta) in enumerate(zip(payments,moves)):
        assert row[3]["transaction"] == tx
        assert row[3]["movement"] == dict(zip(("payer","recipient","service","held_minor"),delta+[0]))
        assert sum(delta)==0
        cash=[a+b for a,b in zip(cash,delta)]
        assert len(cash)==3
        if not i:
            assert cash == r["paid"]
    assert cash == r["after"]
    return target


def challenge(rows):
    sample = next(r for r in rows if r["mode"] == "partial")
    variants = []
    for i in range(7):
        x = copy.deepcopy(sample)
        refund = next(e for e in x["trace"] if e[0]==x["refund_seq"])
        if i==0:
            x["trace"].append(copy.deepcopy(refund))
        if i==1:
            x["available"]+=1
        if i==2:
            refund[3]["movement"]["service"]+=1
            refund[3]["movement"]["recipient"]-=1
        if i==3:
            x["history"][-1]["source_refs"][-1]-=1
        if i==4:
            x["history"][1]["role"]="support"
        if i==5:
            x["world_id"]+=".other"
        if i==6:
            x["after"][0]+=1
            x["after"][1]-=1
        try:
            check(x)
        except AssertionError:
            variants.append(i)
    assert variants==list(range(7))
    return len(variants)


def deterministic(r):
    return {k:v for k,v in r.items() if k not in {"rss_kib","workflow_us","elapsed_us"}}


def seller_only(row):
    """Counterfactual policy on the same facts, not a simulated second transfer."""
    agreed = False
    offer = 0
    for step in row["history"]:
        action = step["action"]
        if isinstance(action,dict) and "answer" in action:
            reply = action["answer"]
            if reply == "acknowledge_cancellation":
                return row["before"][0] - row["paid"][0]
            if isinstance(reply,dict) and "partial" in reply:
                offer = reply["partial"]
        if action=="accept":
            agreed=True
    return offer if agreed else 0


def verify(path, repeat=None):
    rows=load(path)
    keys={(r["seed"],r["mode"]) for r in rows}
    seeds=sorted({r["seed"] for r in rows})
    assert seeds and keys=={(s,m) for s in seeds for m in MODES} and len(rows)==len(keys)
    totals=[check(r) for r in rows]
    if repeat:
        second=load(repeat)
        assert [deterministic(r) for r in rows]==[deterministic(r) for r in second]
    return {"seeds":seeds,"cases":len(rows),"source_events":sum(len(r["trace"]) for r in rows),
            "history_events":sum(len(r["history"]) for r in rows),
            "mutations_rejected":challenge(rows),"paid_cases":sum(bool(x) for x in totals),
            "refunded_minor":sum(totals),"quarantined":sum(r["quarantined"] for r in rows),
            "unconditional_payout_wrong_amount":sum(n!=r["before"][0]-r["paid"][0] for r,n in zip(rows,totals)),
            "seller_only_wrong_amount":sum(seller_only(r)!=n for r,n in zip(rows,totals)),
            "seller_only_unanswered":sum(r["wait_minutes"]>0 and all(s["role"]!="seller" for s in r["history"]) for r in rows),
            "conditional_payout_wrong_amount":sum(r["after"][0]-r["paid"][0]!=n for r,n in zip(rows,totals)),
            "workflow_us_p50":statistics.median(r["workflow_us"] for r in rows),
            "workflow_us_max":max(r["workflow_us"] for r in rows),
            "rss_kib_max":max(r["rss_kib"] or 0 for r in rows) or None}


if __name__ == "__main__":
    print(json.dumps(verify(*sys.argv[1:]),ensure_ascii=False))
