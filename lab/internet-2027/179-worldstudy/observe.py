"""Read-only study instrument for closed R6 game saves. No schema modifications."""
import collections
import hashlib
import json
import sqlite3
from pathlib import Path


def need(x, msg):
    if not x:
        raise ValueError(msg)


def file_digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def hrow(h, row):
    b = json.dumps(list(row), ensure_ascii=False, separators=(",", ":")).encode()
    h.update(len(b).to_bytes(8, "big"))
    h.update(b)


def observe(path, seed, days, residents=12):
    p = Path(path).resolve(strict=True)
    need(not any(Path(str(p)+s).exists() for s in ("-wal","-journal")), "refuse active database")
    with sqlite3.connect(p.as_uri()+"?mode=ro&immutable=1",uri=True) as db:
        db.execute("pragma query_only=on")
        need(db.execute("pragma quick_check").fetchone()==("ok",),"sqlite integrity")
        now=int(db.execute("select value from meta where key='now'").fetchone()[0])
        need(now==days*1440,"incomplete time")
        catalog=json.loads(db.execute("select value from meta where key='net97_catalog'").fetchone()[0])
        need(catalog in ({"mode":"empty","version":1},{"mode":"modern","version":1}),"unknown catalog")
        has=db.execute("select count(*) from sqlite_master where type='table' and name='founding_150_data'").fetchone()[0]
        rec={s:(request,pid,json.loads(op)) for s,request,pid,op in db.execute("select seq,request,product,op from founding_150_data order by seq")} if has else {}
        allh,orgh,producth=hashlib.sha256(),hashlib.sha256(),hashlib.sha256()
        founders={}; credits=collections.Counter(); bills=collections.Counter()
        people=set(); cohort=set(); postauthors=set(); died=set(); seen=set(); projects={}; prior_work=collections.defaultdict(list)
        counts=dict(events=0,posts=0,authors=0,sponsor_minor=0,founding_actions=0,starts=0,ready=0,closed=0,buys=0,action_minutes=0,founding_minutes=0,payday_minor=0,living_minor=0)
        first_story=first_post=None; previous_t=0
        for seq,t,k,who,raw in db.execute("select seq,t,kind,subject,payload from events order by seq"):
            need(seq==counts["events"]+1 and previous_t<=t<=now,"event clock/sequence")
            previous_t=t;e=json.loads(raw); need(e["type"]==k,"type/index")
            counts["events"]+=1
            row=(seq,t,k,who,raw);hrow(allh,row)
            if seq<=residents+1:
                hrow(orgh,row)
                if seq==1:
                    need(k=="world_created" and e["seed"]==seed and e["residents"]==residents,"wrong generated world")
                else:
                    need(k=="born" and e["id"] not in cohort,"invalid initial cohort")
                    cohort.add(e["id"])
            if k=="born": people.add(e["id"])
            if k=="died": died.add(e["id"])
            if k=="payday":
                credits[e["id"]]+=e["amount_minor"];counts["payday_minor"]+=e["amount_minor"]
            if k=="living_costs":
                bills[e["id"]]+=e["amount_minor"];counts["living_minor"]+=e["amount_minor"]
            if k=="creator_income": counts["sponsor_minor"]+=e["amount_minor"]
            if k=="action_resolved":
                for a in e["actions"]:
                    if a["ok"]:
                        counts["action_minutes"]+=a["minutes"]
                        for author,eff in a["effects"]:
                            if eff["type"]=="post":
                                need(author==e["id"] and author in people,"unbound post")
                                counts["posts"]+=1;postauthors.add(author)
                                if first_post is None:first_post=dict(kind="first_post",actor=author,seq=seq,minute=t)
            own=k=="effects" and e.get("cause")=="founding_agreement_150_v1"
            need(own==(seq in rec),"unattached/missing founder receipt")
            if own:
                req,pid,op=rec[seq]; person=e["id"]; action=op["kind"]
                need(req not in seen and who==person and person in people,"duplicate request/wrong actor")
                seen.add(req); counts["founding_actions"]+=1
                counts["founding_minutes"]+={"career":0,"start":15,"work":30,"ready":10}.get(action,2)
                hrow(producth,(seq,req,pid,op))
                if action=="start":
                    need(pid==0,"invalid project origin")
                    projects[seq]=[person,t];counts["starts"]+=1
                elif action not in ("career",):
                    need(pid in projects,"dangling project")
                    if action=="work":prior_work[(pid,person)].append(seq)
                    if action=="ready":
                        counts["ready"]+=1
                        if first_story is None and prior_work[(pid,person)]:
                            first_story=dict(kind="first_linked_ready",actor=person,origin_actor=projects[pid][0],project=pid,origin_seq=pid,work_seq=prior_work[(pid,person)][0],seq=seq,minute=t)
                    elif action=="close":counts["closed"]+=1
                    elif action=="buy":counts["buys"]+=1
        need(len(seen)==len(rec) and len(cohort)==residents,"orphan receipt/incomplete cohort")
        counts["authors"]=len(postauthors);quiet=cohort-postauthors
        return dict(seed=seed,days=days,minute=now,catalog=catalog["mode"],counts=counts,
                    initial_sha256=orgh.hexdigest(),journal_sha256=allh.hexdigest(),receipts_sha256=producth.hexdigest(),
                    story=first_story or first_post,accountless=None,
                    observed_never_posters=dict(n=len(quiet),survived=len(quiet-died),payday_minor=sum(credits[i] for i in quiet),
                        living_minor=sum(bills[i] for i in quiet)),
                    db_bytes=p.stat().st_size)
