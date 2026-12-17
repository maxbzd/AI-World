"""Independent SQLite oracle over closed, synthetic output from verify.py."""
import json, sqlite3, sys
from pathlib import Path

def rows(p, where="", params=()):
    # These are closed lab databases. Never ignore uncheckpointed writes.
    if p.with_name(p.name+"-wal").exists() and p.with_name(p.name+"-wal").stat().st_size:
        raise ValueError("close and checkpoint the synthetic database before auditing")
    with sqlite3.connect(p.resolve().as_uri()+"?mode=ro&immutable=1",uri=True) as c:
        return c.execute("SELECT seq,t,kind,subject,payload FROM events "+where+" ORDER BY seq",params).fetchall()

def require(ok, msg):
    if not ok: raise ValueError(msg)

def audit(base, joint, report):
    prefix=rows(base); allrows=rows(joint)
    require(len(prefix)==report["prefix"] and allrows[:len(prefix)]==prefix,"original journal prefix changed")
    tail=allrows[len(prefix):]
    require([r[2] for r in tail]==["registry","effects","effects","action_resolved"],"unexpected journal suffix")
    registration,install,permission,paid=[json.loads(r[4]) for r in tail]
    require(registration["record"]["request"]["actor"]==report["owner"],"different owner")
    action,=paid["actions"]
    money=[(who,d["amount"]) for who,d in action["effects"] if d["type"]=="cash"]
    require(money==[(report["payer"],-12345),(report["owner"],12345)],"cash deltas differ")
    record,=[d["record"] for _,d in action["effects"] if d["type"]=="digital"]
    for envelope in [install,permission]:
        require(envelope["effects"][0][1]["record"]["command"]["target"]==record["command"]["target"],"wrong app")
    require(record["command"]["world_id"]==registration["record"]["request"]["world_id"],"wrong scope")
    require(record["command"]["target"]==report["digital_receipt"]["target"] and record["source_refs"]==[tail[1][0],tail[2][0]],"wrong references")
    require(tail[-1][0]==report["digital_receipt"]["seq"],"receipt row mismatch")

def main(out):
    result=json.loads((out/"result.json").read_text())
    seeds=list(result["controls"])
    for copy in ["first","second"]:
        for (i,j), triple in zip([(0,1),(1,0),(0,0)],result["matches"],strict=True):
            base=out/f"base-{seeds[i]}.db"; save=out/f"{copy}-{i}-{j}"/"world.db"
            audit(base,save,triple[0])
            bad={**triple[0],"owner":-1}
            try: audit(base,save,bad)
            except ValueError as e: require(str(e)=="different owner","wrong negative result")
            else: raise ValueError("negative control accepted")
    print("6 complete journal prefixes and payment rows verified; 6 false owners refused")
if __name__=="__main__": main(Path(sys.argv[1]))
