"""Audit complete native diagnostics without promoting a failed chronology check."""
import argparse,hashlib,json,math,re,statistics
from functools import lru_cache
from collections import defaultdict
from pathlib import Path
from run import MEASURED
from observe import need
H=re.compile(r"[0-9a-f]{64}\Z")
YEAR=range(179101,179113)
@lru_cache(maxsize=1)
def capture_pins():
    raw=Path(__file__).with_name("capture-pins.json").read_bytes()
    need(hashlib.sha256(raw).hexdigest()=="8eeff9a8288ead1208026ffea1d9498ad90bc2400c008b3a8381918c45e47ae8","untrusted evidence manifest")
    return json.loads(raw)["measurements"]

def authentic(row,include_time=False):
    # These sealed observations originate in a separately pinned preceding commit.
    # A mutable report, filename, caller flag or SHA supplied by the input is not authority.
    key=f"{row['seed']}{row['arm']}{'split' if row['split'] else ''}"
    pin=capture_pins().get(key);need(pin is not None,"unknown/unmatched capture")
    canonical=json.dumps({k:v for k,v in row.items() if k!="elapsed_s"},sort_keys=True,
                         ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
    need(hashlib.sha256(canonical).hexdigest()==pin["deterministic"],"unmatched archived observations")
    secs=row.get("elapsed_s");need(type(secs) in (int,float) and math.isfinite(secs) and secs>=0,"invalid elapsed time")
    if include_time:need(secs==pin["elapsed_s"],"unmatched archived timing")

def envelope(row):
    need(row.get("schema")==1 and row.get("game_sha256")==MEASURED,"wrong host/schema")
    n=row["seed"];arm=row["arm"];days=row["days"]
    need(arm in ("A","B","C") and type(n)==int and type(days)==int and days>0,"bad identity")
    need(row["minutes"]==days*1440 and row["native_replay"] is True,"not a replayed horizon")
    need(all(H.fullmatch(row[k]) for k in ("initial","journal","receipts")),"invalid evidence hash")
    need(row["accountless"] is None,"nonposting cannot prove account status")
    counts=row["event_counts"];total=sum(counts.values())
    need(counts.get("born",0)>=12 and counts.get("world_created")==1 and counts.get("action_resolved",0)>0 and all(type(v)==int and v>0 for v in counts.values()),"no native population/activity")
    strict=row["strict_gate"];seqs=row["earliest_disorder"];reorders=row["reorders"];future=row["beyond_horizon"]
    need(type(reorders) is int and type(future)is int and 0<=reorders<total and 0<=future<total,"invalid clock observations")
    if reorders:
        need(isinstance(seqs,list) and len(seqs)==2 and 1<=seqs[0]["seq"]==seqs[1]["seq"]-1<total and seqs[0]["minute"]>seqs[1]["minute"],"unsupported order inversion")
    else:need(seqs is None,"spurious disorder")
    if reorders or future:need(strict=={"passed":False,"reason":"event clock/sequence"},"hid chronology failure")
    if strict.get("passed") is True:
        x=strict.get("observer",{})
        expected={"seed","days","minute","catalog","counts","initial_sha256","journal_sha256","receipts_sha256","story","accountless","observed_never_posters","db_bytes"}
        need(isinstance(x,dict) and set(x)==expected and all(H.fullmatch(x[k]) for k in ("initial_sha256","journal_sha256","receipts_sha256")),"incomplete strict observer")
        need(x.get("seed")==n and x.get("days")==days and x.get("minute")==row["minutes"] and x.get("counts",{}).get("events")==total and x.get("initial_sha256")==row["initial"],"unbacked strict pass")
    else:need(strict.get("passed") is False and bool(strict.get("reason")),"unexplained verdict")
    for shelf in (row["shelf"],row["end_shelf"]):
        need(type(shelf["live"]) is int and shelf["live"]>=0 and sum(shelf["eligibility"].values())==79,"invalid shelf evidence")
        need(shelf["eligibility"]==({"candidate":79} if arm=="C" else {"no_builtins":79}) and shelf["live"]==0,"unbacked live/eligibility label")
        need(("no_builtins" in shelf["eligibility"])==(arm!="C"),"incorrect catalog label")
    obs=row["observed"];need(all(type(v)==int and v>=0 for v in obs.values()),"invalid count")
    if arm=="A":need(all(obs[k]==0 for k in ("starts","closed","purchases","founding_minutes","ready")),"founding happened in OFF")
    if obs["ready"]:need(obs["starts"]>=obs["ready"],"release without origin")
    q=row["initial_never_posters"];need(0<=q["survived"]<=q["n"]<=12,"invalid cohort")
    story=row["story"]
    if story:
        need(type(story["minute"])==int and 0<=story["minute"]<=row["minutes"] and type(story["actor"])==int and 1<=story["actor"]<=counts["born"],"unknown story actor/time")
        seq=story["seq"];need(1<seq<=total and story["actor"]>0,"dangling story")
        if story["type"]=="linked_ready":need(obs["ready"]>0 and 0<story["origin_seq"]<story["work_seq"]<seq,"unlinked release")
        else:need(story["type"]=="first_post" and obs["posts"]>0,"invented post")
    authentic(row)
    return row

def assemble(rows):
    blocks=defaultdict(dict)
    for row in rows:
        r=envelope(row); key=(r["seed"],r["days"],r["split"]);arm=r["arm"]
        need(type(r["split"]) is bool and arm not in blocks[key],"duplicate seed/arm");blocks[key][arm]=r
    if not blocks:raise ValueError("no evidence")
    for key,v in blocks.items():
        need(len({r["initial"] for r in v.values()})==1,"unmatched generation within triple")
    origins={}; seeds={}
    for (seed,days,split),arms in blocks.items():
        for r in arms.values():
            need(origins.setdefault(r["initial"],seed)==seed and seeds.setdefault(seed,r["initial"])==r["initial"],"different seeds share initial evidence or one seed has multiple origins")
    annual=[blocks[s,365,False] for s in YEAR if (s,365,False) in blocks and set(blocks[s,365,False])==set("ABC")]
    def dif(metric,x,y):return [g[x]["observed"][metric]-g[y]["observed"][metric] for g in annual]
    def stats(nums):return None if not nums else dict(min=min(nums),median=statistics.median(nums),max=max(nums))
    complete=len(annual)
    return dict(expected_years=12,measured_years=complete,qualified_years=sum(all(r["strict_gate"]["passed"] for r in g.values()) for g in annual),
        missing_or_partial=[s for s in YEAR if set(blocks.get((s,365,False),{}))!=set("ABC")],
        long_arms=sorted(blocks.get((179210,1095,False),{})),diffs={k:{p:stats(dif(k,*p.split("-"))) for p in ("B-A","C-B")} for k in ("posts","starts","ready","purchases","salary_minor","living_costs_minor","action_minutes","founding_minutes")},
        identical_empty_modern=sum((g["B"]["journal"],g["B"]["receipts"])==(g["C"]["journal"],g["C"]["receipts"]) for g in annual),
        accountless_effect=None,november_accepted=False)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("jsons",type=Path,nargs="+");p.add_argument("--require-accepted",action="store_true")
    a=p.parse_args();out=assemble([json.loads(f.read_text()) for f in a.jsons]);print(json.dumps(out,ensure_ascii=False,indent=2))
    if a.require_accepted and not out["november_accepted"]:raise SystemExit(2)
