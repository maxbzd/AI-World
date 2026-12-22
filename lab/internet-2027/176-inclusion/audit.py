"""Read CLOSED fictional R6 profiles only; no names, text, accounts or mutable handles."""
import argparse
import collections
import hashlib
import json
import sqlite3
from pathlib import Path

PREFIX = "Без сети · "
D = 1440
KEYS = ("sleep_explicit_min", "work_label_days", "employee_pay_minor", "met", "book", "pass",
        "creator_income_minor", "dividends_minor", "creative_work_minor", "extra_pay_minor",
        "try_meet", "try_book", "try_pass", "attempts", "missed", "refused", "minutes", "cost_minor", "posts", "outgoing_messages")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def report(path):
    path = Path(path).resolve(strict=True)
    if any(Path(str(path)+s).exists() for s in ("-wal", "-journal")):
        raise ValueError("Close/checkpoint the profile before analysing it")
    c = sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)
    try:
        return audit(c)
    finally:
        c.close()


def audit(c):
    end = int(c.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
    people, journals, trace, seen = {}, hashlib.sha256(), [], collections.Counter()
    first = None
    for seq, t, k, raw in c.execute("SELECT seq,t,kind,payload FROM events ORDER BY seq"):
        e = json.loads(raw)
        if e["type"] != k:
            raise ValueError("event kind mismatch")
        journals.update(json.dumps([seq,t,k,raw],ensure_ascii=False,separators=(",",":")).encode()+b"\n")
        if first is None and k!="world_created": raise ValueError("missing world root")
        if k == "world_created":
            if first is not None:
                raise ValueError("mixed roots")
            first = (e["seed"], e["start"], e["pack_hash"])
        elif k == "born":
            if e["real"]:
                raise ValueError("excluded: not an entirely fictional world")
            people[e["id"]] = dict(age=max(0,int((t-e["born"])/(365.25*D))), job=e["profession"],
                                   schedule=(e.get("occupation") or {}).get("schedule"), cash=e["cash_minor"],
                                   devices=collections.defaultdict(list), workdays=set(), founder=False,
                                   keys=collections.Counter(), steps=[])
        if k in ("payday","business_monthly"):
            for i,amt in ([(e["id"],e["amount_minor"])] if k=="payday" else e["wages"]):
                people[i]["keys"]["employee_pay_minor"] += amt
            for i,amt in e.get("dividends",[]):
                people[i]["keys"]["dividends_minor"]+=amt
                if amt > 0: people[i]["founder"] = True  # conservatively exclude paid owners
        if k=="creator_income": people[e["id"]]["keys"]["creator_income_minor"]+=e["amount_minor"]
        if k=="work_monthly": people[e["id"]]["keys"]["creative_work_minor"]+=e["income_minor"]
        if k not in ("effects", "action_resolved"):
            continue
        actor=e["id"]
        arow=people[actor]; keys=arow["keys"]
        for a in (e.get("actions") or [{"effects":e.get("effects",[]),"primitive":{},"ok":False}]):
            p, fx = a["primitive"], a["effects"]
            kind=p.get("kind"); offline=e.get("intent","").startswith(PREFIX)
            completed=False; met=None
            if offline:
                require(kind=="meet" or (kind=="leisure" and p.get("activity")=="book") or
                        (kind=="buy" and p.get("category")=="transit_pass_month"),"unexpected offline route")
                if not a["ok"]: require(not fx, "refusal changed the world")
                keys["attempts"] += 1
                route={"meet":"try_meet","leisure":"try_book","buy":"try_pass"}.get(kind)
                if route: keys[route]+=1
            if kind=="spend_time" and p.get("activity")=="work_extra" and a["ok"]:
                keys["extra_pay_minor"]+=sum(d["amount"] for i,d in fx if i==actor and d["type"]=="cash")
            for i, delta in fx:
                typ=delta["type"]; row=people[i]
                if typ=="found_business" or (typ=="stake" and delta.get("pct",0)>0): row["founder"]=True
                if typ=="post": row["keys"]["posts"]+=1
                if typ=="message" and kind=="message" and a["ok"] and i==actor:
                    row["keys"]["outgoing_messages"]+=1
                if typ=="life":
                    rec=delta["record"]
                    if rec["change"]=="week":
                        for day,label in rec["days"]:
                            if label.startswith("Работа"): row["workdays"].add(day)
                    if i==actor and rec["change"]=="session" and rec["entry"]["activity"]=="book" and rec.get("skill") and a["ok"]:
                        if offline:
                            require(kind=="leisure" and rec["entry"]["at"]==t and rec["entry"]["minutes"]==a["minutes"] and
                                    rec["entry"]["subject"]==p.get("subject") and not completed,"incorrect book effect")
                        keys["book"]+=1; completed=True
                if typ=="relation" and kind=="meet" and a["ok"] and i==p["who"] and delta["with"]==actor:
                    if offline:
                        require(delta.get("d",0)>0 and any(j==actor and d.get("type")=="relation" and d.get("with")==i and d.get("d",0)>0 for j,d in fx),
                                "meeting lacks reciprocal effect")
                    met=i
                if typ=="gain_item":
                    if offline and delta["category"]=="transit_pass_month" and i==actor:
                        if any(b<=t and (days==0 or t-b<days*D) for b,days in row["devices"]["transit_pass_month"]):
                            raise ValueError("already owned pass")
                        cash=[d["amount"] for j,d in fx if j==actor and d["type"]=="cash"]
                        require(kind=="buy" and len(cash)==1 and delta["valid_days"]>0 and not completed,"pass requires one debit and one valid entitlement")
                        charge=-cash[0]
                        require(charge>0 and charge==a["price"]["minor"] and a["ok"],"pass debit mismatches the receipt")
                        completed=True
                    row["devices"][delta["category"]].append((t,delta["valid_days"]))
                    if i==actor and delta["category"]=="transit_pass_month": keys["pass"]+=1
            if offline and kind=="meet" and a["ok"] and met is None:
                require(any(i==actor and d.get("type")=="relation" and d.get("with")==p["who"] and d.get("d",0)<0 for i,d in fx),"no native evidence of a missed meeting")
            if met is not None:
                keys["met"]+=1; people[met]["keys"]["met"]+=1; completed=True
            if p.get("activity")=="sleep" and a["ok"] and kind in ("spend_time","leisure"):
                keys["sleep_explicit_min"]+=a["minutes"]
            if not offline: continue
            if not a["ok"]: keys["refused"]+=1
            elif kind=="meet" and met is None: keys["missed"]+=1
            require(completed or not a["ok"] or (kind=="meet" and met is None),"unsupported positive claim")
            charge=-sum(d["amount"] for i,d in fx if i==actor and d["type"]=="cash")
            keys["cost_minor"]+=charge; keys["minutes"]+=a["minutes"]
            status="effect" if completed else ("missed" if a["ok"] else "refused")
            seen[kind+":"+status]+=1
            line=dict(seq=seq,t=t,id=actor,action=kind,status=status,minutes=a["minutes"],cost_minor=charge)
            if met is not None: line["peer"]=met
            if len(trace)<9 or not any(x["action"]==kind and x["status"]==status for x in trace):
                trace.append(line)
            if len(arow["steps"])<4: arow["steps"].append(line)
    if not first or not people: raise ValueError("empty world")
    cash=sorted(p["cash"] for p in people.values())
    groups=collections.defaultdict(list)
    for i,p in people.items():
        s=p["schedule"] or ("catalogue" if p["job"] else "no_job")
        has=lambda k:any(b<=end and (d==0 or d>0 and end-b<d*D) for b,d in p["devices"][k])
        device=has("smartphone") or has("desktop_pc") or has("laptop")
        connection=(has("smartphone") and has("mobile_plan_month") or (has("desktop_pc") or has("laptop")) and has("internet_home_month"))
        p["keys"]["work_label_days"]=len(p["workdays"])
        for g in ["all", "age:"+("under18" if p["age"]<18 else "18-34" if p["age"]<35 else "35-59" if p["age"]<60 else "60+"),
                  "initial_schedule:"+s, "initial_cash:"+("lower" if p["cash"]<=cash[(len(cash)-1)//2] else "upper"),
                  "equipment_at_end:"+("device_and_plan" if connection else "device_no_plan" if device else "no_device"),
                  "outgoing_in_window:"+("0-1" if p["keys"]["outgoing_messages"]+p["keys"]["posts"]<=1 else "2+")]:
            groups[g].append(p)
    def summary(v):
        return {"n":len(v),"authors":sum(bool(p["keys"]["posts"]) for p in v),
                **{k:sum(p["keys"][k] for p in v) for k in KEYS}}
    ordinary=sorted((i,p) for i,p in people.items() if p["job"] and not p["founder"])
    ordinary.sort(key=lambda ip:(not ip[1]["steps"],ip[0]))
    return dict(seed=first[0],world_pack_hash=first[2],start=first[1],end=end,
                events_seq_sha256=journals.hexdigest(),routes=dict(sorted(seen.items())),
                groups={g:summary(v) for g,v in sorted(groups.items())},trace=trace,
                ordinary=[dict(id=i,age_at_entry=p["age"],job_at_entry=p["job"],**summary([p]),steps=p["steps"]) for i,p in ordinary[:3]])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("db"); x=ap.parse_args()
    print(json.dumps(report(x.db),ensure_ascii=False,sort_keys=True,indent=2))
