"""Independent read-only extract of narrow source facts from a generated worker market.
Never exports the SQLite file, the raw event text, CVs, course answers, or private messages.
"""
import contextlib
import hashlib
import json
import sqlite3
from pathlib import Path
from halfyear import Invalid, require, stamp

def read_primary(db, observations):
    # Independent pass: roles, applications, invitation and order are discovered from source
    # event types, not supplied by the narrative or its list of successes.
    with contextlib.closing(sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro",uri=True)) as c:
        c.execute("pragma query_only=on")
        require(c.execute("pragma quick_check").fetchall()==[("ok",)],"damaged primary")
        rows=c.execute("select seq,t,kind,subject,payload from events order by seq").fetchall()
        clock=int(c.execute("select value from meta where key='now'").fetchone()[0])
    h=hashlib.sha256();parts={};all_pay=[];optional=[];header=None
    records=[]
    def put(key,val):
        require(key not in parts,"ambiguous source: "+key);parts[key]=val
    for seq,t,k,who,raw in rows:
        stamp([seq,t,k,who,raw],h)
        e=json.loads(raw);mark=dict(seq=seq,minute=t,raw_sha256=hashlib.sha256(raw.encode()).hexdigest())
        if k=="world_created":
            require(seq==1,"wrong primary header");header={k:e[k] for k in ("seed","residents","pack","pack_hash","start")}
        elif k=="vacancy132":
            r=e["record"];q=r["req"];op=q["op"]
            if op["type"]=="sign":
                require(r["hire"] and r["hire"]["candidate"]==q["actor"],"no signed native hire")
                put("sign",dict(**mark,actor=q["actor"],application=op["application"],**r["hire"]))
        elif k=="creative_v1":
            q=e["record"]["request"];op=q["action"]
            if op["kind"]=="invite":
                put("invite",dict(**mark,actor=q["actor"],target=op["recipient"],board=op["board"]))
            if op["kind"]=="answer":
                put("answer",dict(**mark,actor=q["actor"],invitation=op["invitation"],accept=op["accept"]))
        elif k=="freelance_v1":
            r=e["record"];q=r["command"];op=q["action"]
            records.append((seq,q["request_id"]))
            if op["op"]=="open":
                put("open",dict(**mark,actor=q["actor"],request_id=q["request_id"],service=op["terms"]["service"]))
            if op["op"]=="select":
                put("select",dict(**mark,actor=q["actor"],order=op["order"],worker=op["worker"]))
            if op["op"]=="accept":
                put("settlement",dict(**mark,actor=q["actor"],order=op["order"],request_id=q["request_id"],transfer=r["transfer"]))
        elif k=="business_monthly":
            all_pay.extend(dict(**mark,firm=e["id"],actor=p,amount_minor=amt) for p,amt in e["wages"] if amt>0)
        elif k=="action_resolved" and t<=clock:
            for i,a in enumerate(e["actions"]):
                p=a["primitive"];kind=p["kind"];activity=p.get("activity")
                allowed=(kind=="leisure" and activity in ("walk","series","games","phone","sport","party")) or (kind=="spend_time" and activity in ("exercise","relax","socialize"))
                if allowed and a["ok"] is True and a["minutes"]>0 and who==e["id"]:
                    optional.append(dict(**mark,index=i,kind=kind,activity=activity,actor=who,minutes=a["minutes"]))
    require(header and all(k in parts for k in ["sign","invite","answer","open","select","settlement"]),"incomplete primary events")
    hire,pay=parts["sign"],parts["settlement"]
    parts["payroll"]=next((v for v in all_pay if v["seq"]>pay["seq"] and v["firm"]==hire["company"] and v["actor"]==hire["candidate"]),None)
    require(parts["payroll"],"no source payroll")
    actors=(hire["candidate"],parts["select"]["worker"])
    parts["ordinary"]={str(a):next((v for v in optional if v["actor"]==a and v["seq"]>pay["seq"]),None) for a in actors}
    require(all(parts["ordinary"].values()),"no sourced discretionary activity")
    parts["settlement_request_seqs"]=[s for s,key in records if key==pay["request_id"]]
    return dict(schema=1,header=header,clock=clock,journal=h.hexdigest(),events=len(rows),source=parts,native_reads=observations)

