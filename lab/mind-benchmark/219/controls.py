"""Local, open controls. Not a simulation backend or evidence from a platform."""
from pathlib import Path
import sqlite3
from world import dump, need
def seats(root):
    path=Path(root)/"seats.db"; need(not path.exists(),"fresh test directory")
    a=sqlite3.connect(path);b=sqlite3.connect(path);g=sqlite3.connect(path)
    a.executescript("CREATE TABLE requests(seq INTEGER PRIMARY KEY,rid TEXT UNIQUE,person TEXT,route TEXT,result TEXT);")
    def request(db,rid,person,route):
        db.execute("BEGIN IMMEDIATE")
        try:
            old=db.execute("SELECT seq,person,route,result FROM requests WHERE rid=?",(rid,)).fetchone()
            if old:
                need(old[1:3]==(person,route),"request reuse");db.commit();return old[0]
            occupied=db.execute("SELECT count(*) FROM requests WHERE result='seat'").fetchone()[0]
            result=("unavailable" if person=="G" and route=="web" else "waitlist" if occupied else "seat")
            seq=db.execute("INSERT INTO requests(rid,person,route,result) VALUES(?,?,?,?)",(rid,person,route,result)).lastrowid
            db.commit();return seq
        except: db.rollback();raise
    first=request(a,"B-1","B","web");second=request(b,"V-1","V","web")
    again=request(b,"B-1","B","web");request(g,"G-web","G","web");request(g,"G-desk","G","walk")
    def read(db):return [list(x) for x in db.execute("SELECT seq,rid,person,route,result FROM requests ORDER BY seq")]
    observed=read(g)
    for db in (b,g,a):db.close()
    with sqlite3.connect(path) as after: reopened=read(after)
    after.close()
    need(first==again and second!=first and observed==reopened and [x[-1] for x in observed]==["seat","waitlist","unavailable","waitlist"],"seat or offline route")
    return {"journal":observed,"repeat_seq":again,"reopened_rows":len(reopened),"ordering":"fixed ordering; not concurrency evidence"}
def classify(events,cutoff):
    # Publisher can observe confirmed events only up to cutoff; opinions are not facts.
    groups={}
    for i,ev in enumerate(events):
        seq,root,kind,actor=ev;need(type(seq) is int and seq>0 and (i==0 or events[i-1][0]<seq),"journal order")
        if seq>cutoff or kind=="private":continue
        g=groups.setdefault(root,{"fact":False,"consequences":set(),"readers":set(),"reactions":set(),"refs":[]})
        g["refs"].append(seq)
        if kind=="effect":g["consequences"].add(actor)
        elif kind=="observed":g["fact"]=True
        elif kind=="read":g["readers"].add(actor)
        elif kind=="like":g["reactions"].add(actor)
        else:need(kind=="retell","unknown public event")
    return {k:dict(fact=v["fact"],consequences=len(v["consequences"]),readers=len(v["readers"]),reactions=len(v["reactions"]),refs=v["refs"]) for k,v in groups.items()}
def editorial():
    data=[("relationship","retell",1)]+[("relationship","like",i) for i in range(100)]+[("relationship","read",i) for i in range(4)]+[("line","observed",1),("line","read",3),("line","read",4),("line","effect",3),("line","effect",4),("secret","private",3),("tomorrow","observed",3)]
    data=[[i+1,*x] for i,x in enumerate(data)];cut=len(data)-1
    out=classify(data,cut)
    need(set(out)=={"line","relationship"} and out["line"]["fact"] and not out["relationship"]["fact"],"fact or stale cutoff")
    return {"journal":data,"cutoff":cut,"available":out,"selection_by_consequence":max(out,key=lambda k:out[k]["consequences"]),
            "selection_by_reactions":max(out,key=lambda k:out[k]["reactions"]),"definition":"affected residents; not human importance or truth of rumors"}

def concurrent_seat(root):
    from threading import Barrier
    from concurrent.futures import ThreadPoolExecutor
    path=Path(root)/"race.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE form(slot INTEGER PRIMARY KEY CHECK(slot=1), person TEXT UNIQUE, request TEXT UNIQUE)")
    db.close()
    barrier=Barrier(2)
    def submit(user):
        db=sqlite3.connect(path,timeout=4)
        try:
            barrier.wait(timeout=5)
            with db:
                cursor=db.execute("INSERT OR IGNORE INTO form VALUES(1,?,?)",(user,"op-"+user))
                return user,cursor.rowcount
        finally:db.close()
    with ThreadPoolExecutor(2) as ex: replies=dict(ex.map(submit,["B","V"]))
    with sqlite3.connect(path) as db:
        row=db.execute("SELECT person,request FROM form WHERE slot=1").fetchone()
        need(row and replies[row[0]]==1 and sum(replies.values())==1,"double acceptance")
        again=db.execute("INSERT OR IGNORE INTO form VALUES(1,?,?)",row).rowcount
        n=db.execute("SELECT count(*) FROM form").fetchone()[0]
    db.close()
    need(again==0 and n==1,"race retry changed world")
    # Keep nondeterministic identity out of the reproducible digest. Validate its receipt above.
    return {"submitted":len(replies),"accepted":sum(replies.values()),"declined":sum(1-v for v in replies.values()),"retry_inserts":again,"persisted":n,"observer":"two connected synthetic SQLite clients; winner intentionally not scored"}

def three_editions():
    journal=[
      [1,"publish","root",None],[2,"reprint","print-1","root"],
      [3,"reprint","print-2","print-1"],[4,"reprint","print-3","print-2"],
      [5,"read",14,"root"],[6,"read",15,"print-3"],[7,"correction","rev","root"],
      [8,"read",15,"rev"]]
    def opinion(who,items):
        parents={};corrections=set(); seen=[]
        for seq,op,actor,ref in items:
            if op in {"publish","reprint","correction"}:
                need(ref is None or ref in parents,"source missing")
                parents[actor]=ref
                if op=="correction":corrections.add(actor)
            elif op=="read" and actor==who:
                need(ref in parents,"read before publish");seen.append((seq,ref))
        roots=set()
        for _,key in seen:
            while parents[key] is not None:key=parents[key]
            roots.add(key)
        return {"decision":("unknown" if not seen else "decline" if any(k in corrections for _,k in seen) else "follow"),"known_roots":len(roots),"receipt_refs":[s for s,_ in seen]}
    observed={str(n):opinion(n,journal) for n in [14,15,16]};alt=opinion(15,journal[:-1])
    need([observed[str(n)]["decision"] for n in (14,15,16)]==["follow","decline","unknown"] and alt["decision"]=="follow","undelivered information or missing correction")
    return {"journal":journal,"observed":observed,"without_delivery_15":alt,"observer":"scripted rules; recipients only; game source trace separately"}
