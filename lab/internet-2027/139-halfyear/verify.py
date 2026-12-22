"""Offline verifier for the independent stand. This does not authorize a release."""
import argparse
import json
from pathlib import Path
import sys
from compare import contrast, load
from halfyear import Invalid, require
from story_check import audit, challenge
from summarize import summarize

def verify(root):
    m=json.loads((root/"manifest.json").read_text())
    a=load(root/"controls.jsonl"); b=load(root/"contrasts.jsonl")
    aa=summarize(a);ab=contrast(a,b)
    require(aa["complete_control_group"] and not ab["missing"],"12 complete paired controls required")
    # A changed OFF outcome makes the evidence/report meaningful but forbids readiness.
    require(ab["changed_pair_count"]==0,"four-module OFF regression; inspect contrasts")
    stories=[]
    for file in ("assigned.json","holdout.json"):
        row=json.loads((root/file).read_text());checked=audit(row)
        require(row["header"]["pack_hash"]==a[0]["sides"][0]["pack_hash"]==8264747651685679731,"native 64-bit pack ID mismatch")
        checked["bad_projections_rejected"]=len(challenge(row));stories.append(checked)
    require(stories[0]["seed"]!=stories[1]["seed"],"reused demonstration seed for holdout")
    comp=json.loads((root/"composition.json").read_text())
    require(comp["base"]==m["base"] and comp["pins"]=={str(i):m["pins"][str(i)]["sha"] for i in (132,133,134,136)},"mismatched composition pins")
    return dict(independent_stand=True,native_aa_pairs=aa["pairs"],native_ab_pairs=ab["measured_pairs"],stories=stories,
                integrated_halfyear=False,missing_months=m["unaccepted_months"],
                excluded="No accepted Jan–Jun desktop/runtime and no proof of spontaneous cross-module selection.")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--dir",type=Path,default=Path(__file__).resolve().parent);a=p.parse_args()
    try:print(json.dumps(verify(a.dir),indent=2,ensure_ascii=False))
    except (Invalid,OSError,ValueError,KeyError,TypeError,IndexError) as e:
        print("BLOCKED:",e,file=sys.stderr);sys.exit(2)
