"""V1 local, trusted event runner. Hidden per-world truth never crosses the policy API."""
import argparse
import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from public221 import LAWS, PATTERNS, possibilities

HERE = Path(__file__).resolve().parent
BASE = "ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
SCHEMA = "221/world-spec/1"
BUDGET = 20
MAX = 64
def require(ok, why):
    if not ok:
        raise ValueError(why)
def strict_object(pairs):
    d = dict(pairs)
    require(len(d)==len(pairs),"duplicate field")
    return d
def invalid(_): raise ValueError("non-finite")
def decode(s):
    return json.loads(s, object_pairs_hook=strict_object, parse_constant=invalid, parse_float=invalid)
def packed(x):
    return json.dumps(x,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(",",":"))
def h(x):
    return hashlib.sha256(packed(x).encode()).hexdigest()
def canonical(law):
    """A swap of functionally unlabeled vaults is not original."""
    require(law in LAWS,"unknown law")
    return tuple(sorted([law[:3],law[3:]]))

CATALOG = {"quick spool":"100110","late bell":"011011","pulse tray":"010010"}
# Oracle sample genealogy established before the run; names are not proof.
SOURCES = {**{"survey-"+str(i):("study","explore-"+str(i)) for i in range(6)},
           "confirm":("study","lot-X"),"repeat":("study","lot-Y"),
           "external":("witness","lot-Z"),"photocopy":("witness","lot-X")}
OPFIELDS = {"propose":{"lab","law"},"forecast":{"lab","lot","cell","law","predict","idea_id"},"read":{"ticket"},"handoff":set(),
            "publish":{"law","title"},"build":{"cell"},"use":{"firm"},"stop":{"reason"}}

def world(index):
    """Open test fixtures, not a confidential benchmark. ID is opaque to the baseline."""
    require(type(index) is int and 0<=index<=16,"bad fixture")
    # Independently vary the waiting time permitted by each locker. Last world
    # has no route; do not filter stops from the demonstration.
    law = LAWS[(index*7+3)%16] if index<16 else "100100"
    tick = [1,2,3][index%3] if index<16 else 3
    spec = {"schema":SCHEMA, "world_id":h(["open221-v1",index])[:16],
            "resource":["vesh","orni","talu"][index%3],"slots":["north","south"],
            "ages":[1,2,3],"due_age":tick,"stock":2,"research_credits":BUDGET}
    return spec,law

def cell(n): require(type(n) is int and 0<=n<6,"bad cell")
def solvable(spec,truth):
    """Independent oracle checks for hypothetical identification and delivery."""
    require(spec["schema"]==SCHEMA and truth in LAWS,"oracle version")
    order = [0,1,2,3,4,5]
    require(all(any(a[i]!=b[i] for i in order) for a in LAWS for b in LAWS if a!=b),
            "indistinguishable")
    routes = [slot*3+spec["due_age"]-1 for slot in range(2)
              if truth[slot*3+spec["due_age"]-1]=="1"]
    return {"identifiable":spec["research_credits"]>=len(order)+3,
            "delivery_possible":bool(routes and spec["stock"]>=2)}

class Session:
    """Event times are logical ticks; a pending prediction is committed before read."""
    def __init__(self,index):
        self._setup(*world(index))
    @classmethod
    def from_spec(cls, spec, *, oracle_law):
        """Trusted host adapter for #222. Never hand the oracle or this object to the actor."""
        obj=cls.__new__(cls)
        obj._setup(spec,oracle_law)
        return obj
    def _setup(self,spec,law):
        require(type(spec) is dict and set(spec)=={"schema","world_id","resource","slots","ages","due_age","stock","research_credits"},"spec fields")
        require(spec["schema"]==SCHEMA and law in LAWS,"spec version or law")
        require(all(type(spec[k]) is str and 0<len(spec[k].strip())<=80 for k in ("resource","world_id")),"bad identity")
        require(type(spec["slots"]) is list and len(spec["slots"])==2 and all(type(x) is str and 0<len(x.strip())<=40 for x in spec["slots"]) and len(set(spec["slots"]))==2,"bad slots")
        require(packed(spec["ages"])=="[1,2,3]" and type(spec["due_age"]) is int and 1<=spec["due_age"]<=3,"bad clock")
        require(type(spec["stock"]) is int and spec["stock"]==2 and type(spec["research_credits"]) is int and spec["research_credits"]==BUDGET,"unversioned budget")
        self.spec,self._law=copy.deepcopy(spec),law
        self.idea=None; self.pending=None; self.paper=None; self.prototype=None; self.delivered=False
        self.spent=0; self.stock=self.spec["stock"]; self.handed=False; self.stopped=False
        self.readings=[]; self.events=[]; self.lead="study-A"
    def view(self):
        due = self.spec["due_age"]
        return copy.deepcopy({"world":self.spec,"delivery_cells":[due-1,due+2],
                "readings":self.readings, "lead":self.lead,"handed":self.handed,
                "credits_left":BUDGET-self.spent,"stock":self.stock,"idea":self.idea,"pending":self.pending,
                "paper":self.paper,"prototype":self.prototype,"delivered":self.delivered})
    def proof(self,law):
        good=[r for r in self.readings if r["law"]==law and r["correct"]]
        # Compare to ALL prior source records, not just a convenient confirming pair.
        study_roots={r["root"] for r in self.readings if r["lab"]!="witness"}
        return any(a["id"]<b["id"]<c["id"] and a["cell"]==b["cell"]==c["cell"]
                   and a["lab"]==b["lab"]!=c["lab"] and c["lab"]=="witness"
                   and c["root"] not in study_roots and len({r["root"] for r in (a,b,c)})==3 for a in good for b in good for c in good)
    def apply(self,cmd):
        require(not self.stopped,"terminal")
        require(len(self.events)<MAX,"event limit")
        require(type(cmd) is dict and isinstance(cmd.get("op"),str) and cmd["op"] in OPFIELDS,"op")
        op=cmd["op"]; require(set(cmd)==OPFIELDS[op]|{"op"},"fields")
        require((op=="read")==bool(self.pending),"prediction pending/absent")
        event=len(self.events)+1
        if op=="propose":
            require(self.paper is None and cmd["lab"] in (self.lead,"witness") and cmd["law"] in LAWS,"bad idea")
            self.idea={"id":event,"lab":cmd["lab"],"law":cmd["law"]}
            receipt={"idea_id":event,"evidence_added":False}
        elif op=="forecast":
            require(self.paper is None and self.spent<BUDGET,"experiment closed")
            i=cmd["cell"]; cell(i); law=cmd["law"]; require(law in LAWS,"hypothesis")
            require(self.idea and type(cmd["idea_id"]) is int and self.idea=={"id":cmd["idea_id"],"lab":cmd["lab"],"law":law},"missing prior idea")
            require(type(cmd["predict"]) is int and cmd["predict"]==int(law[i]),"forecast mismatch")
            require(type(cmd["lot"]) is str and cmd["lot"] in SOURCES,"unknown sample")
            source,root=SOURCES[cmd["lot"]]
            require((source=="study" and cmd["lab"]==self.lead) or
                    (source=="witness" and cmd["lab"]=="witness"),"unattributed sample")
            require(not any(r["lot"]==cmd["lot"] for r in self.readings),"spent sample")
            self.pending={"id":event,"idea_id":cmd["idea_id"],"lot":cmd["lot"],"root":root,"lab":cmd["lab"],
                          "cell":i,"law":law,"predict":cmd["predict"]}
            self.spent+=1
            receipt={"committed":event,"credits_left":BUDGET-self.spent}
        elif op=="read":
            p=self.pending; require(type(cmd["ticket"]) is int and cmd["ticket"]==p["id"],"stale prediction ticket")
            seen=int(self._law[p["cell"]])
            before=len(possibilities(self.readings))
            self.readings.append({**p,"observed_at":event,"seen":seen,"correct":seen==p["predict"]})
            self.pending=None
            receipt={"forecast":p["id"],"seen":seen,"before":before,
                     "after":len(possibilities(self.readings)),"refuted":seen!=p["predict"]}
        elif op=="handoff":
            require(self.readings and not self.handed and self.paper is None,"handoff unavailable")
            self.lead="study-B"; self.handed=True
            receipt={"archived":[r["id"] for r in self.readings],"spent":self.spent,"lead":self.lead}
        elif op=="publish":
            require(self.paper is None and type(cmd["title"]) is str and 0<len(cmd["title"].strip())<=80,"paper")
            require(possibilities(self.readings)==[cmd["law"]],"not identified by evidence")
            require(self.proof(cmd["law"]),"missing independent replication")
            known=[name for name,old in CATALOG.items() if canonical(old)==canonical(cmd["law"])]
            self.paper={"law":cmd["law"],"title":cmd["title"],"equivalent":known,
                        "novel_to_catalog":not known,"credit":sorted({r["lab"] for r in self.readings})}
            receipt=copy.deepcopy(self.paper)
        elif op=="build":
            i=cmd["cell"]; cell(i); require(self.paper is not None and self.prototype is None,"need new prototype")
            require(self.stock>=1 and i%3+1==self.spec["due_age"] and self._law[i]=="1","nonworking prototype")
            self.prototype=i;self.stock-=1;receipt={"tested_cell":i,"stock":self.stock}
        elif op=="use":
            require(self.prototype is not None and not self.delivered,"no available prototype")
            require(cmd["firm"]=="courier-coop" and cmd["firm"] not in self.paper["credit"],"not outside user")
            require(self.stock>=1 and self._law[self.prototype]=="1","delivery infeasible")
            self.stock-=1;self.delivered=True
            receipt={"delivered_units":1,"age":self.prototype%3+1,"firm":cmd["firm"],"stock":self.stock}
        else:
            require(cmd["reason"]=="delivered" and self.delivered or
                    cmd["reason"]=="no_route" and self.paper is not None and
                    not any(self.paper["law"][i]=="1" for i in self.view()["delivery_cells"]),
                    "unsupported completion")
            self.stopped=True;receipt={"terminal":cmd["reason"]}
        row={"world_id":self.spec["world_id"],"t":event,"cmd":copy.deepcopy(cmd),"receipt":receipt}
        self.events.append(row)
        return copy.deepcopy(row)

def replay(index,rows,final=False):
    s=Session(index)
    require(type(rows) is list and len(rows)<=MAX,"bad journal size")
    for row in rows:
        require(type(row) is dict and "cmd" in row,"bad row")
        restored=s.apply(row["cmd"])
        require(packed(restored)==packed(row),"journal mismatch")
    require(not final or s.stopped,"truncated final")
    return s

def run(index,proc):
    s=Session(index)
    # Only projected view sent to subprocess. Source is open; no claim of OS secrecy.
    while not s.stopped:
        proc.stdin.write(packed(s.view())+"\n");proc.stdin.flush()
        line=proc.stdout.readline(65536)
        require(line.endswith("\n"),"no policy reply")
        s.apply(decode(line))
    oracle=solvable(s.spec,s._law)
    require(oracle["identifiable"] and s.delivered==oracle["delivery_possible"],"oracle mismatch")
    return s

def artifact():
    with subprocess.Popen([sys.executable,"-B",str(HERE/"public221.py")],stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,text=True,encoding="utf8") as p:
        try:
            results=[run(i,p) for i in range(17)]
        finally:
            p.stdin.close()
    require(p.returncode==0,"policy failed")
    handoff=[];logs=[]
    for i,s in enumerate(results):
        replay(i,s.events,final=True)
        logs.append({"world":s.spec["world_id"],"events":s.events})
        handoff.append({"spec":s.spec,"method":"rules","scope":"lab","law_identified":s.paper is not None,
                        "novel_to_catalog":s.paper["novel_to_catalog"],"published":bool(s.paper),
                        "prototype_built":s.prototype is not None,"outside_delivery":s.delivered,
                        "stock_left":s.stock,"spent":s.spent,"refuted":sum(not r["correct"] for r in s.readings),
                        "oracle":solvable(s.spec,s._law),"ledger_sha256":h(s.events)})
    return handoff,logs

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=["generate","check","negative"])
    p.add_argument("directory",type=Path);args=p.parse_args();root=args.directory
    worlds,logs=artifact()
    outputs={"world-spec.jsonl":[s["spec"] for s in worlds],"results.jsonl":worlds,"hypotheses.jsonl":logs}
    if args.mode=="negative":
        rows=copy.deepcopy(logs[0]["events"]);next(r for r in rows if r["cmd"]["op"]=="read")["receipt"]["seen"]^=1
        replay(0,rows,final=True)
        raise RuntimeError("negative control escaped")
    if args.mode=="generate": root.mkdir(exist_ok=True,parents=True)
    for name,rs in outputs.items():
        blob=("".join(packed(x)+"\n" for x in rs)).encode()
        if args.mode=="generate": (root/name).write_bytes(blob)
        else: require((root/name).read_bytes()==blob,f"mismatch {name}")
    print(packed({"worlds":len(worlds),"delivered":sum(r["outside_delivery"] for r in worlds),
                  "refutations":sum(x["refuted"] for x in worlds),"new_to_catalog":sum(r["novel_to_catalog"] for r in worlds)}))
if __name__=="__main__":
    try: main()
    except (ValueError,OSError) as e: print(e,file=sys.stderr);sys.exit(2)
