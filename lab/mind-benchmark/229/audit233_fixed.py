"""Targeted independent retest of the amended, exact #233 public candidate."""
import argparse, copy, json, sys
from pathlib import Path
from audit233 import (SHA, BASE, blob, digest, run, need, doc, rows, enc, load,
                      count_open209, actor_gate, checks)

FIXED="0548a024b6d1d05d8602cdc8c471fd1007ebc234"

def verify(package, old, obj):
    def git(*a):return run(["git","-C",str(obj),*a])
    body=git("cat-file","commit",FIXED).split(b"\n\n",1)[0].splitlines()
    need([x for x in body if x.startswith(b"parent ")]==[f"parent {SHA}".encode()],"WRONG_PARENT")
    tree=git("ls-tree","-rz",FIXED+":lab/mind-benchmark/233").rstrip(b"\0").split(b"\0")
    checked={}
    for line in tree:
        tag,name=line.split(b"\t",1); mode,kind,oid=tag.decode().split()
        need(mode=="100644" and kind=="blob","GIT_TYPE")
        label=name.decode();f=package/label;raw=f.read_bytes()
        need(not f.is_symlink() and blob(raw)==oid,"GIT_BYTES:"+label)
        checked[label]=raw
    man=doc(package/"manifest.json")
    need(set(checked)==set(man["files"])|{"manifest.json"},"PACKAGE_INVENTORY")
    for label,m in man["files"].items():
        need(len(checked[label])==m["bytes"] and digest(checked[label])==m["sha256"],"MANIFEST:"+label)
    for label in ("manifest.lock","matrix.json","evidence.json"):
        need(checked[label]==(old/label).read_bytes(),"CHANGED_EVIDENCE:"+label)
    need(man["remote_submit"] is False and man["independent_approval"] is False,"NO_ADMISSION")
    return len(checked)

def compare(package,supply):
    public=rows(supply/"209/evidence/public.jsonl")
    plan=rows(supply/"209/evidence/plan.jsonl")
    attempts=rows(supply/"209/evidence/attempts.jsonl")
    independent=count_open209(public,plan,attempts)
    sys.path.insert(0,str(package))
    fixed=load(package/"candidate.py","fixed_candidate")
    original=fixed.pair(plan,attempts,public)
    need(original["states"]=={"blocked":96,"ok":11,"error":10,"abstained":3},"WRONG_RECOUNT")
    need(original["planned"]==original["primary"]==independent["planned"]==120,"WRONG_DENOMINATOR")
    outs={}
    def deny(name,reason,rows=attempts,plan=plan,public=public):
        try:fixed.pair(plan,rows,public)
        except ValueError as err:
            need(reason in str(err),(name,reason,str(err)));outs[name]=str(err)
        else: raise ValueError("accepted:"+name)
    ok=next(i for i,x in enumerate(attempts) if x["status"]=="ok")
    bad=next(i for i,x in enumerate(attempts) if x["status"]=="error")
    for name,field,value,reason in [
        ("raw_normalized_mismatch","raw_output",enc({**attempts[ok]["output"],"intent":"Another invented wish"}),"raw_output/output mismatch"),
        ("foreign_event","event_refs",["another-synthetic-world:1"],"event has no selection-world evidence"),
        ("empty_success","output",None,"empty success"),
        ("fallback_relabel","fallback_for","toy-source","wrong origin"),
    ]:
        a=copy.deepcopy(attempts);a[ok][field]=value;deny(name,reason,a)
    p=copy.deepcopy(plan);p[0]["world_id"]="other-fixture-world";deny("wrong_world","observation/world",plan=p)
    deny("missing_failure","missing original",attempts[:bad]+attempts[bad+1:])
    need(fixed.pair(list(reversed(plan)),list(reversed(attempts)),public)==original,"ORDER_CHANGED_RECOUNT")
    return {"candidate":FIXED,"parent":SHA,"independent":independent,"rejected_as_expected":outs,
            "reordered_recount_exact":True,"operator":actor_gate(supply),"release":False,"weight_quality":"unknown"}

def main():
    p=argparse.ArgumentParser()
    for x in ("candidate_fixed","candidate_original","objects","inputs"):p.add_argument(x,type=Path)
    a=p.parse_args()
    m=verify(a.candidate_fixed.resolve(),a.candidate_original.resolve(),a.objects.resolve())
    result=compare(a.candidate_fixed.resolve(),a.inputs.resolve())
    result["package_files"]=m;result["unchanged_pinned_documents"]=["manifest.lock","matrix.json","evidence.json"]
    print(json.dumps(result,sort_keys=True,indent=2))
if __name__=="__main__":main()
