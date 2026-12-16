"""Independent assertions over #144's exports and #145's original trace."""
import copy
import json
from pathlib import Path
import statistics
import sys

from baseline import PILOT, HOLDOUT

MODES = {"cancel": 17345, "partial": 3457, "exchange": 0, "appeal": 5000}


def require(ok, info):
    if not ok:
        raise ValueError(info)


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def order(row):
    a, b = row["REVIEW144"], row["CASE145"]
    mode = a["mode"]
    require((a["seed"],mode)==(b["seed"],b["mode"]) and b["world_id"]==f"sim145.{a['seed']}.{mode}", "wrong world")
    require(b["before"] == [65000000,30000000,5000000], "opening amounts")
    credit = MODES[mode]
    cancelled = mode=="cancel"
    idx = {n: (tm, kind, data) for n, tm, kind, data in b["trace"]}
    require(len(idx)==len(b["trace"]), "duplicate event")
    p = b["payment"]
    q = b["order"]
    handover = b["delivery_seq"]
    require(b["lot"] < q < p < handover, "wrong chain")
    require(idx[b["lot"]][1]=="stores" and idx[q][1]=="checkout", "not a sale")
    require(idx[handover][1]=="delivery" and
            idx[handover][2]["source_refs"][:2]==[q,p] and
            idx[handover][2]["action"]==("cancel" if cancelled else "receive"), "handover")
    require(b["received"]==int(not cancelled), "quantity")
    money = [x for x,v in idx.items() if v[1]=="payment"]
    require(money==([p,b["refund_seq"]] if credit else [p]), "charge count")
    history = b["history"]
    require([x["seq"] for x in history] == [n for n,v in idx.items() if v[1]=="returns"], "missing stages")
    require(history[0]["role"]=="buyer" and history[1]["role"]=="seller", "wrong roles")
    last = handover
    for step in history:
        seq = step["seq"]
        t, kind, data = idx[seq]
        refs = step["source_refs"]
        require(seq > last and t == step["at_minute"] and t >= idx[last][0], "return chronology")
        require(refs == data["source_refs"] and step["stage"] == data["stage"] and
                refs[:3] == [q,p,handover] and (last==handover or refs[3:4]==[last]), "return sources")
        last = seq
    if credit:
        require(history[-1]["stage"]=={"paid":{"refund_seq":b["refund_seq"],
                "transaction_id":p,"total_minor":credit}}, "dispute without matching credit")
    else:
        require(history[-1]["stage"]=="replaced" and b["refund_seq"] is None, "replacement")
    after = b["before"].copy()
    for i, seq in enumerate(money):
        tx = idx[seq][2]
        require(tx["transaction"]==p, "wrong transaction")
        m = tx["movement"]
        require(m["held_minor"]==0, "unreleased hold")
        vector = [m[k] for k in ("payer","recipient","service")]
        fee = 345*credit//17345
        if not i:
            require(vector==[-17345,17000,345] and tx["status"]=="settled", "sale")
        else:
            require(handover<seq and vector==[credit,-credit+fee,-fee]
                    and tx["status"]==("refunded" if cancelled else "partially_refunded"), "refund")
        after = [x+y for x,y in zip(after,vector,strict=True)]
        if not i:
            require(after==b["paid"], "initial payment balances")
    require(after==a["cash_after_review"]==b["after"], "balances")
    require(a["observations"]==int(not cancelled), "duplicate or ghost review")
    if cancelled:
        require(a["links"]==[] and a["credit"] is None and a["before"] is None and a["after"] is None, "cancel scored")
    else:
        require(a["credit"]==("partial" if credit else "none") and (a["before"],a["after"])==(2,4), "credit or rating")
        require(len(a["links"])==3, "incorrect thread")
        require(a["links"][0][0]<history[0]["seq"] and a["links"][1][0]>last, "review vs return sequence")
        prev=None
        last_minute=idx[handover][0]
        for seq,minute,links in a["links"]:
            require(minute>=last_minute, "review time reversal")
            last_minute=minute
            require(seq not in idx and seq>(prev or handover) and minute>=idx[handover][0], "invalid chronology")
            require(links==[q,p,handover]+([prev] if prev else []), "source references")
            prev=seq
    return a["seed"], mode


def direct(row):
    seed = row["seed"]
    old, off, case, noise, cli = [row[key] for key in ("base","off","THREAD","NOISE","operator")]
    require(all(x["seed"]==seed for x in (old,off,case,noise)), "wrong baseline")
    for k in ("sha256","events","buy","sold","reviews","meetings"):
        require(old[k]==off[k], "OFF changed")
    require(off["reviews"]==0 and off["events"]>0, "empty run or review in OFF")
    require(case["digest"]==row["repeat_digest"] and len(row["workflow_us"])==2, "repeat")
    require(case["purchase"]["direct"]["seq"]<case["published"]<case["answered"]<case["corrected"]<case["withdrawn"], "order")
    require(case["purchase"]!=case["other"] and
            case["other"]["direct"]["seq"]<case["published"], "unseparated sales")
    require(noise["older_edit_unchanged"] is True, "old complaint boosted")
    require(case["before"]["buyers"]==1 and case["before"]["positive"]==0 and case["before"]["wilson_95"][1]>.79,"one complaint")
    require(case["after"]["buyers"]==1 and case["after"]["mean_stars"]==5 and case["item"]["mean_stars"]==3, "correction")
    require((noise["all_messages_positive"],noise["all_messages"],noise["confirmed"]["positive"],noise["confirmed"]["buyers"])==(4,9,4,5), "noise")
    require(cli["accepted"]["reason"]=="applied" and cli["retry"]["reason"]=="replayed" and
            cli["retry"]["event_refs"]==cli["accepted"]["event_refs"]==[cli["revision"]], "lost response")
    require(all(x["accepted"] and x["amount_minor"]==0 and x["cost_minutes"]==0
                for x in (cli["accepted"],cli["retry"])), "implicit charge")
    require(cli["sale"]["seller"]==case["seller"] and cli["sale"]["product"]==case["product"] and
            cli["sale"]["purchase"]==case["purchase"] and cli["after_week"]["buyers"]==1 and
            cli["after_week"]["mean_stars"]==5, "operator case")
    a,b=cli["future"]["original"],cli["future"]["edited"]
    require(a["events"]==b["events"]>0 and a["sha256"]==b["sha256"] and a["meetings"]==b["meetings"],"changed future")
    return seed


def direct_mutations(one):
    count = 0
    for path, bad in [
        (["off", "sha256"], ""),
        (["THREAD", "other"], one["THREAD"]["purchase"]),
        (["THREAD", "corrected"], one["THREAD"]["answered"]),
        (["THREAD", "item", "mean_stars"], one["THREAD"]["after"]["mean_stars"]),
        (["NOISE", "confirmed", "buyers"], 9),
        (["NOISE", "older_edit_unchanged"], False),
        (["operator", "retry", "event_refs"], [1]),
        (["operator", "accepted", "amount_minor"], 1),
        (["operator", "future", "edited", "sha256"], ""),
        (["operator", "future", "edited", "meetings"], -1),
    ]:
        row = copy.deepcopy(one)
        cursor = row
        for key in path[:-1]:
            cursor = cursor[key]
        cursor[path[-1]] = bad
        try:
            direct(row)
        except ValueError:
            count += 1
        else:
            raise ValueError(("accepted direct mutation", path))
    return count


def mutations(one):
    count=0
    for field,path,value in [
        ("REVIEW144",["links",0,2,0],1), ("REVIEW144",["links",2,2,3],0),
        ("REVIEW144",["links",2,0],1), ("REVIEW144",["observations"],2),
        ("REVIEW144",["credit"],"none"), ("CASE145",["world_id"],"other"),
        ("CASE145",["paid",2],0), ("CASE145",["history",0,"role"],"seller"),
        ("CASE145",["history",1,"at_minute"],-1), ("CASE145",["history",1,"source_refs",0],0),
        ("REVIEW144",["links",2,1],0), ("CASE145",["after",1],0), ("CASE145",["received"],0), ("CASE145",["refund_seq"],0),
    ]:
        row=copy.deepcopy(one)
        p=row[field]
        for k in path[:-1]:
            p=p[k]
        p[path[-1]]=value
        try:
            order(row)
        except ValueError:
            count+=1
        else:
            raise ValueError(("accepted mutation",path))
    return count


def main(root):
    sample=[]
    for name,seeds in [("pilot",PILOT),("fresh",HOLDOUT)]:
        group=read(root/(name+".jsonl"))
        require([direct(r) for r in group]==seeds,"incomplete direct set")
        sample+=group
    initial = read(Path(__file__).with_name("preflight.jsonl"))
    require([x["seed"] for x in initial] == PILOT, "initial controls")
    for old, row in zip(initial, sample[:len(PILOT)], strict=True):
        require(all(old[k]==row["base"][k] for k in
                    ("sha256","events","buy","sold","reviews","meetings")), "changed baseline")
    combined=read(root/"joint.jsonl")
    expected=[(s,m) for s in PILOT+PILOT+HOLDOUT for m in MODES]
    require([order(row) for row in combined]==expected,"missing joint cases")
    for a,b in zip(combined[:16],combined[16:32],strict=True):
        require(a["REVIEW144"]==b["REVIEW144"] and a["CASE145"]["trace"]==b["CASE145"]["trace"],"integration repeat")
    m=mutations(combined[1])
    d=direct_mutations(sample[0])
    require(m==14 and d==10,"missing mutants")
    print(json.dumps(dict(
        paired=len(sample),events=sum(x["off"]["events"] for x in sample),
        buy=sum(x["off"]["buy"] for x in sample),attributed=sum(x["off"]["sold"] for x in sample),
        active=sum(x["operator"]["future"]["edited"]["events"] for x in sample),
        active_meet=sum(x["operator"]["future"]["edited"]["meetings"] for x in sample),
        baseline_ms=statistics.median(x["base"]["run_ms"] for x in sample),
        off_ms=statistics.median(x["off"]["run_ms"] for x in sample),
        original_week_ms=statistics.median(x["operator"]["future"]["original"]["run_ms"] for x in sample),
        reviewed_week_ms=statistics.median(x["operator"]["future"]["edited"]["run_ms"] for x in sample),
        workflow_us=statistics.median(v for x in sample for v in x["workflow_us"]),
        peak_kib=max(x["peak_kib"] for x in sample),joint=len(combined), rejected_joint_mutants=m, rejected_direct_mutants=d), indent=2))


if __name__=="__main__":
    main(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent)
