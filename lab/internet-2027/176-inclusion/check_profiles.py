"""Adversarial checks on closed, explicitly fictional studio and joint profiles.
Never modify input DBs. Native report uses private copies; publish no player content."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from audit import audit, open_closed, require, PREFIX


def reject(operation, match):
    try: operation()
    except ValueError as exc:
        require(match in str(exc), "unexpected failure type")
    else: raise ValueError("false green: "+match)


def mutate(c, seq, transform):
    raw=c.execute("SELECT payload FROM events WHERE seq=?", (seq,)).fetchone()[0]
    e=json.loads(raw);transform(e["actions"][0],e["id"])
    c.execute("UPDATE events SET payload=? WHERE seq=?", (json.dumps(e),seq))


def verify_witnesses(c, witnesses):
    """Independent completeness oracle: relationship evidence identifies meetings, not Busy."""
    r=audit(c)
    expected=[]
    for t,raw in c.execute("SELECT t,payload FROM events WHERE kind='action_resolved' ORDER BY seq"):
        e=json.loads(raw); actor=e["id"]
        if not e["intent"].startswith(PREFIX):continue
        for a in e["actions"]:
            p=a["primitive"]
            if not a["ok"] or p["kind"]!="meet":continue
            other=p["who"]
            links={(i,d["with"]) for i,d in a["effects"] if d["type"]=="relation" and d["d"]>0}
            if {(actor,other),(other,actor)}<=links:
                expected.append((actor,other,t,a["minutes"]))
    require(len(expected)==r["routes"].get("meet:effect",0)>0,"no matching attended meetings")
    found=[]
    for w in witnesses:
        require(w["before_free"] is True and w["after_free"] is False and w["last_minute_free"] is False,
                "inconsistent occupancy witness")
        found.append(tuple(w[k] for k in ("actor","peer","at","minutes")))
    require(found==expected,"witness list mismatch")
    return len(expected)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("studio","joint","witnesses","candidate","stock"):ap.add_argument("--"+k,required=True,type=Path)
    x=ap.parse_args()
    with contextlib.ExitStack() as stack:
        st=stack.enter_context(contextlib.closing(open_closed(x.studio)))
        joint=stack.enter_context(contextlib.closing(open_closed(x.joint)))
        audit(joint)
        witnesses=[json.loads(line) for line in x.witnesses.read_text().splitlines() if line.strip()]
        n=verify_witnesses(st,witnesses);require(n>=2,"need multi-meeting control")
        reject(lambda: verify_witnesses(st,witnesses[1:]),"witness list mismatch")
        for seq,fn,reason in [
            (30,lambda a,i:a["effects"].append([i+1,{"type":"cash","amount":-32787}]),"only for the buyer"),
            (30,lambda a,i:next(d for _,d in a["effects"] if d["type"]=="gain_item").update(tier="premium"),"tier"),
            (30,lambda a,i:next(d for _,d in a["effects"] if d["type"]=="gain_item").update(valid_days=1),"validity"),
            (35,lambda a,i:next(d["record"]["skill"] for _,d in a["effects"] if d.get("record",{}).get("change")=="session").update(minutes=0),"book skill minutes"),
            (35,lambda a,i:next(d["record"]["skill"] for _,d in a["effects"] if d.get("record",{}).get("change")=="session").update(at=0),"book skill timestamp"),
            (61,lambda a,i:a.update(effects=[[j,d] for j,d in a["effects"] if not(j!=i and d.get("record",{}).get("change")=="busy")]),"participant busy"),
            (231,lambda a,i:a["effects"].append([a["primitive"]["who"],{"type":"life","record":{"change":"busy"}}]),"participant busy"),
        ]:
            with contextlib.closing(sqlite3.connect(":memory:")) as copy:
                st.backup(copy);mutate(copy,seq,fn)
                reject(lambda: audit(copy),reason)
                if seq==61:reject(lambda:verify_witnesses(copy,witnesses),reason)
        with tempfile.TemporaryDirectory(prefix="qa176-") as tmp:
            def clone(source,name):
                dest=Path(tmp)/name
                with contextlib.closing(sqlite3.connect(dest)) as c:source.backup(c)
                return dest
            def native(binary,db):
                r=subprocess.run([str(binary.resolve()),"report","--db",str(db),"--sample","0"],capture_output=True,text=True,
                                 env={k:v for k,v in os.environ.items() if not k.startswith("AIWORLD_")})
                if r.returncode==0:return r.stdout.splitlines()[0].split()[-1]
                require(r.returncode==1 and "corrupt event payload" in r.stderr,"unexpected native error")
                return "rejected_attention"
            legacy=clone(st,"legacy.sqlite")
            with contextlib.closing(sqlite3.connect(legacy)) as c:
                c.execute("UPDATE events SET payload=json_remove(payload,'$.real') WHERE kind='born'");c.commit()
                reject(lambda:audit(c),"unknown legacy provenance")
                require(audit(c,st)["groups"]==audit(st)["groups"],"legacy summary mismatch")
            same=[]
            for binary in (x.stock,x.candidate):
                original=native(binary,clone(st,"explicit"+str(len(same))+".sqlite"));old=native(binary,legacy)
                require(old==original!="rejected_attention","legacy native digest changed")
                require(native(binary,clone(joint,"attention"+str(len(same))+".sqlite"))=="rejected_attention",
                        "standalone build unexpectedly supports attention")
                same.append(old)
            require(same[0]==same[1],"stock and candidate disagree")
        print(json.dumps(dict(native_legacy_digest=same[0],legacy_requires_exact_reference=True,
              foreign_debit_wrong_tier_wrong_term_missing_peer_busy_extra_busy_rejected=5,
              book_skill_minutes_and_timestamp_mutations_rejected=2,
              complete_studio_witnesses=n,omitted_witness_rejected=True,
              standalone_stock_and_candidate_attention="both rejected: corrupt event payload")))
if __name__=="__main__":main()
