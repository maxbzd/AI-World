"""Offline verifier for the independent stand. This does not authorize a release."""
import argparse
import json
from pathlib import Path
import sys
from compare import contrast, load
from halfyear import Invalid, require
from story_check import audit, challenge
from summarize import summarize, check_pair
import hashlib
from itertools import combinations

def verify(root,require_halfyear=False):
    m=json.loads((root/"manifest.json").read_text())
    a=load(root/"controls.jsonl"); b=load(root/"contrasts.jsonl")
    aa=summarize(a);ab=contrast(a,b)
    require(aa["complete_control_group"] and not ab["missing"],"12 complete paired controls required")
    # A changed OFF outcome makes the evidence/report meaningful but forbids readiness.
    require(ab["changed_pair_count"]==0,"four-module OFF regression; inspect contrasts")
    stories=[]
    for file in ("assigned.json","holdout.json"):
        row=json.loads((root/file).read_text());e=json.loads((root/f"primary-{row['seed']}.json").read_text());checked=audit(row,e)
        require(row["header"]["pack_hash"]==a[0]["sides"][0]["pack_hash"]==8264747651685679731,"native 64-bit pack ID mismatch")
        checked["bad_projections_rejected"]=len(challenge(row,e));stories.append(checked)
    require(stories[0]["seed"]!=stories[1]["seed"],"reused demonstration seed for holdout")
    neg=json.loads((root/"declined.json").read_text());primary=json.loads((root/f"primary-{neg['seed']}.json").read_text())
    require(neg["seed"] not in {r["seed"] for r in stories},"negative control reuses positive seed")
    refusal=audit(neg,primary,True)
    try:audit(neg,primary)
    except Invalid:pass
    else:raise Invalid("declined and independently paid order passed as invitation")
    comp=json.loads((root/"composition.json").read_text())
    require(comp["base"]==m["base"] and comp["pins"]=={str(i):m["pins"][str(i)]["sha"] for i in (132,133,134,136)},"mismatched composition pins")
    read=lambda name:json.loads((root/name).read_text())
    runtime=read("runtime.json");checks=read("checks.json");mat=read("conflicts.json")
    require(runtime["adapter_sha256"]==hashlib.sha256((root/"creative139.rs").read_bytes()).hexdigest()
            and runtime["base"]==comp["base"] and runtime["pins"]==comp["pins"] and runtime["runtime_commit"]==checks["runtime_commit"],"runtime source pin mismatch")
    require(mat["base"]==m["base"] and {tuple(i["pair"]) for i in mat["pairs"]}==set(combinations(range(132,139),2))
            and len(mat["pairs"])==21 and mat["conflicted"]==sum(bool(i["conflicting_paths"]) for i in mat["pairs"]),"incomplete conflict matrix")
    require(set(m["unaccepted_months"])=={99,107,115,123,131,139} and m["accepted_joint_sha"] is None,"a monthly gate was silently promoted")
    for r in (read("pilot-control.json"),read("holdout-control.json")):
        if r["seed"]==149001:check_pair(r,1,holdout=True)
        require(r["same_history"] is True and r["binary_sha256"]==a[0]["binary_sha256"] and r["mutation"]["detected"] is True
                and r["sides"][0]["journal"]==r["sides"][1]["journal"]!=r["mutation"]["journal"],"ineffective native negative control")
    turns=read("turns.json")
    require(sorted(r["residents"] for r in turns)==[8,500],"missing measured day")
    for r in turns:
        ref=next((p for p in b if p["seed"]==r["seed"]),None)
        require(ref and r["residents"]==ref["residents"] and r["binaries"]==ref["binary_sha256"]
                and r["start_journal"]==ref["initial_journal"] and r["same_history"] is True and len(r["sides"])==2
                and r["sides"][0]["journal"]==r["sides"][1]["journal"],"standalone turn not from this sample")
        for side in r["sides"]:
            require([x["day"] for x in side["samples"]]==[1,2,3] and all(x["run_ms"]>0 and x["events"]>0 and x["save_bytes"]>0 for x in side["samples"]),"missing per-day measurement")
    require(checks["binaries"]["aiworld_after"]==checks["binaries"]["aiworld_before"]==b[0]["binary_sha256"][1],"instrumented game executable changed")
    require(not require_halfyear,"full January–June runtime not accepted")
    return dict(negative_control=refusal,independent_stand=True,native_aa_pairs=aa["pairs"],native_ab_pairs=ab["measured_pairs"],stories=stories,
                integrated_halfyear=False,missing_months=m["unaccepted_months"],
                excluded="No accepted Jan–Jun desktop/runtime and no proof of spontaneous cross-module selection.")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--dir",type=Path,default=Path(__file__).resolve().parent);p.add_argument("--require-halfyear",action="store_true");a=p.parse_args()
    try:print(json.dumps(verify(a.dir,a.require_halfyear),indent=2,ensure_ascii=False))
    except (Invalid,OSError,ValueError,KeyError,TypeError,IndexError) as e:
        print("BLOCKED:",e,file=sys.stderr);sys.exit(2)
