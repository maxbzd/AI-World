"""Pair each booking with its R6 outcome. An offer alone is not a meeting."""
import json,sys,tempfile
from pathlib import Path
from measure import run, rows, digest, trace

def lineage(binary,ref):
    seed=85101
    with tempfile.TemporaryDirectory() as d:
        db=Path(d)/"case.db"
        run(binary,db,"reuse",seed)
        events=rows(db)
    expected=next(r for r in json.loads(Path(ref).read_text())["records"] if r["seed"]==seed and r["mode"]=="reuse")
    assert digest(events)==expected["sha256"]
    entries=trace(events)
    offers={x[0]:x for x in entries if x[4]=="offer"}
    pairs=[]
    for book in entries:
        if book[4]!="book":
            continue
        slot=offers[book[5]["slot"]]
        assert slot[0]<book[0] and slot[2]!=book[2] and slot[3]==book[3]
        host,at=slot[2],slot[5]["at_minute"]
        hits=[row for row in entries if row[4]=="meeting" and row[1]==at and row[2]==host]
        assert len(hits)<=1
        answer=None
        if hits:
            outcome=hits[0]
            record=json.loads(events[outcome[0]-1][-1])
            assert outcome[0]>book[0]
            both={(who,d["record"]["other"]) for who,d in record["effects"] if d["type"]=="life" and d["record"]["change"]=="calendar" and d["record"]["attended"]==outcome[5]}
            assert both=={(host,book[2]),(book[2],host)}
            answer={"event":outcome[0],"attended":outcome[5]}
        pairs.append({"app_id":book[3],"host":host,"guest":book[2],"offer":slot[0],"book":book[0],"at_minute":at,"result":answer})
    assert len(pairs)==expected["metrics"]["book"]
    print(json.dumps({"seed":seed,"journal":digest(events),"bookings":pairs},indent=2,ensure_ascii=False))

if __name__=="__main__":
    lineage(sys.argv[1],sys.argv[2])
