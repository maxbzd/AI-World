"""Read CLOSED fictional R6 profiles only; no names, text, accounts or mutable handles."""
import argparse
import collections
import hashlib
import json
import itertools
import sqlite3
from pathlib import Path

PREFIX = "Без сети · "
D = 1440
KEYS = ("sleep_explicit_min", "work_label_days", "employee_pay_minor", "met", "book", "pass",
        "creator_income_minor", "dividends_minor", "creative_work_minor", "extra_pay_minor",
        "try_meet", "try_book", "try_pass", "attempts", "missed", "refused", "minutes", "cost_minor", "posts", "direct_messages", "emitted_messages", "invite_messages")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def open_closed(path):
    path = Path(path).resolve(strict=True)
    if any(Path(str(path)+s).exists() for s in ("-wal", "-journal")):
        raise ValueError("Close/checkpoint the profile before analysing it")
    return sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)

UINT32_MAX = (1 << 32) - 1


def replay_skill(row, rec, t):
    """Path::apply replaces each session's resident/subject snapshot in journal order.
    Only book sessions use the entry's full duration in lesson(); work, walks, etc.
    may credit a different duration. Replay those snapshots, not their entry minutes.
    """
    entry, skill = rec["entry"], rec.get("skill")
    if entry["activity"] == "book":
        require(isinstance(skill, dict), "book lacks a skill snapshot")
        minutes = entry["minutes"]
        require(type(minutes) is int and 0 < minutes <= UINT32_MAX,
                "invalid book duration")
        subject = entry["subject"]
        require(isinstance(subject, str) and bool(subject), "invalid book subject")
        require(type(entry["at"]) is int and type(skill.get("at")) is int and
                entry["at"] == skill["at"] == t, "book skill timestamp mismatch")
        prior = row["skills"].get(subject, 0)
        require(type(skill.get("minutes")) is int and skill["minutes"] == min(UINT32_MAX, prior + minutes),
                "book skill minutes do not match prior snapshot + session")
    if skill is not None:
        require(isinstance(skill, dict) and type(skill.get("minutes")) is int and
                0 <= skill["minutes"] <= UINT32_MAX, "invalid saved skill minutes")
        row["skills"][entry["subject"]] = skill["minutes"]

def report(path, synthetic_reference=None):
    c = open_closed(path)
    ref = None
    try:
        if synthetic_reference is not None:
            ref = open_closed(synthetic_reference)
        return audit(c, ref)
    finally:
        if ref is not None: ref.close()
        c.close()


def verify_fictional(c, reference):
    """Missing legacy flag is unknown, never consent. Only accept an exact synthetic twin."""
    missing = False
    for (raw,) in c.execute("SELECT payload FROM events WHERE kind='born'"):
        birth = json.loads(raw)
        if 'real' not in birth: missing = True
        else: require(birth['real'] is False, "excluded: not an explicitly fictional world")
    if not missing and reference is None: return
    require(reference is not None, "unknown legacy provenance: an explicitly fictional matching reference journal is required")
    rows = "SELECT seq,t,kind,payload FROM events ORDER BY seq"
    for a,b in itertools.zip_longest(c.execute(rows),reference.execute(rows)):
        require(a is not None and b is not None and a[:3]==b[:3], "reference journal mismatch")
        x,y=json.loads(a[3]),json.loads(b[3])
        if a[2]=="born":
            require(y.get("real") is False, "reference is not explicitly fictional")
            x.setdefault("real",False)
        require(json.dumps(x,sort_keys=True)==json.dumps(y,sort_keys=True), "reference journal mismatch")
    q="SELECT value FROM meta WHERE key='now'"
    require(c.execute(q).fetchone()==reference.execute(q).fetchone(), "reference time mismatch")



def audit(c, reference=None):
    verify_fictional(c, reference)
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
            people[e["id"]] = dict(age=max(0,int((t-e["born"])/(365.25*D))), job=e["profession"],
                                   schedule=(e.get("occupation") or {}).get("schedule"), cash=e["cash_minor"],
                                   devices=collections.defaultdict(list), workdays=set(), founder=False,
                                   keys=collections.Counter(), skills={}, steps=[])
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
                require(len(e.get("actions",[]))==1, "compound offline action")
                require(kind=="meet" or (kind=="leisure" and p.get("activity")=="book") or
                        (kind=="buy" and p.get("category")=="transit_pass_month"),"unexpected offline route")
                if not a["ok"]: require(not fx, "refusal changed the world")
                if kind=="leisure" and a["ok"]:
                    sessions=[(i,d["record"]) for i,d in fx if d["type"]=="life" and d["record"]["change"]=="session"]
                    require(len(sessions)==1 and sessions[0][0]==actor and
                            sessions[0][1]["entry"]["activity"]=="book" and
                            sessions[0][1]["entry"]["subject"]==p.get("subject"),
                            "offline book requires exactly one session for the selected subject and resident")
                keys["attempts"] += 1
                route={"meet":"try_meet","leisure":"try_book","buy":"try_pass"}.get(kind)
                if route: keys[route]+=1
            if kind=="spend_time" and p.get("activity")=="work_extra" and a["ok"]:
                keys["extra_pay_minor"]+=sum(d["amount"] for i,d in fx if i==actor and d["type"]=="cash")
            for i, delta in fx:
                typ=delta["type"]; row=people[i]
                if typ=="found_business" or (typ=="stake" and delta.get("pct",0)>0): row["founder"]=True
                if typ=="post": row["keys"]["posts"]+=1
                if typ=="message":
                    row["keys"]["emitted_messages"]+=1
                    if kind=="leisure" and p.get("activity")=="invite": row["keys"]["invite_messages"]+=1
                if typ=="message" and kind=="message" and a["ok"] and i==actor:
                    row["keys"]["direct_messages"]+=1
                if typ=="life":
                    rec=delta["record"]
                    if rec["change"]=="week":
                        for day,label in rec["days"]:
                            if label.startswith("Работа"): row["workdays"].add(day)
                    if rec["change"]=="session": replay_skill(row, rec, t)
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
                        cash=[(j,d["amount"]) for j,d in fx if d["type"]=="cash"]
                        gains=[j for j,d in fx if d["type"]=="gain_item"]
                        require(p.get("seller") is None and len(cash)==1 and cash[0][0]==actor and gains==[actor],
                                "cashier must produce one debit and one entitlement only for the buyer")
                        require(kind=="buy" and len(cash)==1 and delta["valid_days"]>0 and not completed,"pass requires one debit and one valid entitlement")
                        require(p.get("tier")==delta.get("tier")=="budget" and
                                (a.get("price") or {}).get("tier")=="budget" and a["price"].get("category")==p["category"],
                                "receipt or entitlement tier/category mismatch")
                        # This experiment's only measured catalogue: pinned Kyiv R6, budget monthly pass.
                        require(first[2]==8264747651685679731 and delta["valid_days"]==30,
                                "unknown pack or invalid pass validity")
                        charge=-cash[0][1]
                        require(charge>0 and charge==a["price"]["minor"] and a["ok"],"pass debit mismatches the receipt")
                        completed=True
                    row["devices"][delta["category"]].append((t,delta["valid_days"]))
                    if i==actor and delta["category"]=="transit_pass_month": keys["pass"]+=1
            if offline and kind=="meet" and a["ok"] and met is None:
                require(any(i==actor and d.get("type")=="relation" and d.get("with")==p["who"] and d.get("d",0)<0 for i,d in fx),"no native evidence of a missed meeting")
            if offline and kind=="meet" and a["ok"]:
                busy=[j for j,d in fx if d.get("type")=="life" and d["record"]["change"]=="busy"]
                expected=[actor] if met is None else [actor,met]
                require(actor!=p["who"] and sorted(busy)==sorted(expected),"incorrect participant busy effects")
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
                  "direct_plus_posts:"+("0-1" if p["keys"]["direct_messages"]+p["keys"]["posts"]<=1 else "2+"),
                  "emitted_plus_posts:"+("0-1" if p["keys"]["emitted_messages"]+p["keys"]["posts"]<=1 else "2+")]:
            groups[g].append(p)
    def summary(v):
        return {"n":len(v),"authors":sum(bool(p["keys"]["posts"]) for p in v),
                **{k:sum(p["keys"][k] for p in v) for k in KEYS}}
    ordinary=sorted((i,p) for i,p in people.items() if p["job"] and not p["founder"])
    ordinary.sort(key=lambda ip:(not ip[1]["steps"],ip[0]))
    return dict(seed=first[0],world_pack_hash=first[2],start=first[1],end=end,
                events_seq_sha256=journals.hexdigest(),routes=dict(sorted(seen.items())),
                band_changes=[dict(id=i,posts=p["keys"]["posts"],direct_messages=p["keys"]["direct_messages"],
                                   emitted_messages=p["keys"]["emitted_messages"],invite_messages=p["keys"]["invite_messages"])
                              for i,p in sorted(people.items()) if p["keys"]["posts"]+p["keys"]["direct_messages"]<=1<p["keys"]["posts"]+p["keys"]["emitted_messages"]],
                groups={g:summary(v) for g,v in sorted(groups.items())},trace=trace,
                ordinary=[dict(id=i,age_at_entry=p["age"],job_at_entry=p["job"],**summary([p]),steps=p["steps"]) for i,p in ordinary[:3]])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("db"); ap.add_argument("--synthetic-reference",help="closed, known fictional, otherwise identical journal with explicit false on every birth"); x=ap.parse_args()
    try: print(json.dumps(report(x.db, x.synthetic_reference),ensure_ascii=False,sort_keys=True,indent=2))
    except ValueError as exc: ap.exit(2, f"Rejected: {exc}\n")
