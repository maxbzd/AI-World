"""Second-stage #229: independent public fixture check for exactly one #233 SHA."""
import argparse
from collections import Counter, defaultdict
import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import os

SHA = "3ceb42cbfc29505d86734768a8e5f1b2e3ca8c20"
BASE = "ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
PROTOCOL = "bf04c0e1632bf7b633cf87aafca90fe7e20e526ab3e10845833fd1aaba92173c"
PREREG_PINS = {"208":"0d68d876ae702ad0e0276fa5a38aca76d3457fb1",
               "211":"213b0c311d43d9e4e118c4194d90b493cf4de68e",
               "212":"45e4cb9fc1c4dc345bd98eec875961f9880f5393",
               "230":"142505feec1056cdec6208ab8473640b68ac3b06"}
ALL_FIELDS = ("run_id","case_id","method_id","repeat")
ANSWER = {"intent","first_step","rationale","abstain"}
ENV = dict(PATH=os.environ.get("PATH",os.defpath),LANG="C.UTF-8",PYTHONDONTWRITEBYTECODE="1",
           GIT_ALLOW_PROTOCOL="",GIT_NO_LAZY_FETCH="1",GIT_NO_REPLACE_OBJECTS="1",GIT_OPTIONAL_LOCKS="0",
           GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_SYSTEM=os.devnull,CUDA_VISIBLE_DEVICES="",
           HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1")

def need(ok,msg):
    if not ok: raise ValueError(msg)

def run(args,cwd=None,code=0):
    p=subprocess.run(args,cwd=cwd,env=ENV,capture_output=True,timeout=90)
    need(p.returncode==code,(args[:4],p.returncode,p.stderr.decode(errors="replace")[-1200:]))
    return p.stdout

def strict(s):
    def pairs(items):
        ans=dict(items);need(len(ans)==len(items),"JSON_DUPLICATE");return ans
    def fl(x):
        y=float(x);need(math.isfinite(y),"JSON_NONFINITE");return y
    return json.loads(s,object_pairs_hook=pairs,parse_float=fl,parse_constant=fl)

def digest(b): return hashlib.sha256(b).hexdigest()
def blob(b): return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
def rows(p): return [strict(x) for x in p.read_bytes().splitlines()]
def doc(p): return strict(p.read_bytes())
def enc(x): return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"))
def by(seq,fields):
    out={}
    for x in seq:
        k=tuple(x[f] for f in fields);need(k not in out,"DUPLICATE");out[k]=x
    return out

def bind_tree(repo, package, supply):
    def git(*a):return run(["git","-C",str(repo),*a])
    body=git("cat-file","commit",SHA).split(b"\n\n",1)[0].splitlines()
    need([x for x in body if x.startswith(b"parent ")]==[f"parent {BASE}".encode()],"PARENT")
    def check_tree(commit,path,folder):
        for raw in git("ls-tree","-rz",commit+":"+path).rstrip(b"\0").split(b"\0"):
            tag,name=raw.split(b"\t",1);mode,kind,oid=tag.decode().split()
            need(mode in {"100644","100755"} and kind=="blob","BLOB_TYPE")
            dest=folder/name.decode()
            need(dest.is_file() and not dest.is_symlink() and blob(dest.read_bytes())==oid,"BLOB_BYTES")
            yield dest.relative_to(folder).as_posix()
    man=doc(package/"manifest.json")
    top=set(check_tree(SHA,"lab/mind-benchmark/233",package))
    need(top==set(man["files"])|{"manifest.json"},"PACKAGE_INVENTORY")
    for k,h in man["files"].items():
        b=(package/k).read_bytes(); need(len(b)==h["bytes"] and digest(b)==h["sha256"],"PACKAGE_SHA256")
    need(man["remote_submit"] is False and man["independent_approval"] is False,"NO_ADMISSION")
    book=doc(package/"manifest.lock")
    need(book["base"]==BASE and book["repository"]=="maxbzd/AI-World","WRONG_LOCK")
    pins={str(s["task"]):s["sha"] for s in book["inputs"]}
    need(set(pins)==set(map(str,range(208,233))) and all(pins[k]==v for k,v in PREREG_PINS.items()),"WRONG_LOCK")
    expected={f"brief/{p}" for p in check_tree(BASE,"docs/mind-benchmark",supply/"brief")}
    for item in book["inputs"]:
        n=str(item["task"]);need(item["root"]==f"lab/mind-benchmark/{n}","LOCK_ROOT")
        expected |= {n+"/"+p for p in check_tree(item["sha"],item["root"],supply/n)}
    actual={p.relative_to(supply).as_posix() for p in supply.rglob("*") if not p.is_dir()}
    need(actual==expected and not any(p.is_symlink() for p in supply.rglob("*")),"INPUT_INVENTORY")
    return pins,len(top),len(actual)

def good(o):
    return type(o) is dict and set(o)==ANSWER and type(o["abstain"]) is bool and all(
        type(o[k]) is str and 0<len(o[k].strip())<=2000 and len(o[k])<=2000 for k in ANSWER-{"abstain"})

def count_open209(public, planned, attempts):
    obs=by(public,("case_id",));plan=by(planned,ALL_FIELDS);orig=by(attempts,ALL_FIELDS)
    need(plan.keys()==orig.keys(),"PLAN_DENOMINATOR")
    c=Counter(); engines=set()
    for key,row in orig.items():
        p=plan[key]; visible=obs[(p["case_id"],)]
        need(p["world_id"]==visible["world_ref"] and row["event_refs"]==[],"WORLD_OR_EVENT")
        need(row["fallback_for"] is None and all(row[f]==p[f] for f in ("actor","environment","adapter_sha256","seed"))
             and row["model_revision"]==p["revision"],"ORIGIN")
        need(enc(row["cost"])=='{"currency":"USD","minor":0}',"COST")
        s=row["status"]
        need(s in {"ok","abstained","error","blocked","timeout","invalid"},"STATUS")
        if row["actor"]=="real_model":
            need(s=="blocked" and row["raw_output"] is None and row["output"] is None,"UNRUN_MODEL")
            engines.add(row["model_revision"])
        if s in {"ok","abstained"}:
            need(good(row["output"]) and type(row["raw_output"]) is str,"FALSE_SUCCESS")
            raw=strict(row["raw_output"])
            need(good(raw) and enc(raw)==enc(row["output"]) and raw["abstain"]==(s=="abstained"),"RAW_STATUS_MISMATCH")
        else: need(row["output"] is None,"FAILED_OUTPUT")
        c[row["actor"]+":"+s]+=1
    return {"counts":dict(sorted(c.items())),"planned":len(plan),"worlds":len({x["world_id"] for x in planned}),
            "blocked_model_revisions":len(engines),"model_calls_measured":0}

def fails(fn,msg):
    try: fn()
    except ValueError as e: need(str(e)==msg,(msg,str(e)))
    else: raise ValueError("accepted "+msg)

def load(path,name):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def checks(package,supply,pins):
    public=rows(supply/"209/evidence/public.jsonl");pl=rows(supply/"209/evidence/plan.jsonl");at=rows(supply/"209/evidence/attempts.jsonl")
    z=count_open209(public,pl,at); k=next(i for i,x in enumerate(at) if x["status"]=="ok")
    baseline=copy.deepcopy(at)
    tests={}
    for name,field,value,msg in [
        ("empty","output",None,"FALSE_SUCCESS"),
        ("replacement","raw_output",enc({**at[k]["output"],"intent":"Another invented wish"}),"RAW_STATUS_MISMATCH"),
        ("wrong_event","event_refs",["another-synthetic-world:1"],"WORLD_OR_EVENT"),
        ("substitute","fallback_for","synthetic-other","ORIGIN")]:
        x=copy.deepcopy(baseline);x[k][field]=value
        fails(lambda:count_open209(public,pl,x),msg);tests[name]=msg
    fails(lambda:count_open209(public,pl,[x for i,x in enumerate(at) if i!=k]),"PLAN_DENOMINATOR")
    tests["missing"]="PLAN_DENOMINATOR"
    # Purely in-memory reporting-invariant comparison; no modified files, live data or transports.
    sys.path.insert(0,str(package))
    cand=load(package/"candidate.py","candidate_under_review")
    parsed=load(supply/"211/bench211.py","schema_under_review")
    probe={}
    for name,field,value in [
        ("replaced_raw_output","raw_output",enc({**at[k]["output"],"intent":"Another invented wish"})),
        ("unbound_event_reference","event_refs",["another-synthetic-world:1"])]:
        x=copy.deepcopy(at);x[k][field]=value
        need(cand.pair(pl,x)==cand.pair(pl,at),"candidate gap no longer reproduced")
        parsed.rows("attempts",(enc(x[k])+"\n").encode())
        probe[name]="accepted by pair() and rows(); cut at pinned byte inventory, not an observed fabricated result"
    pre=doc(supply/"230/protocol.json")
    p230=(supply/"230/protocol.json").read_bytes()
    need(digest(p230)==PROTOCOL and (supply/"232/inputs/230/protocol.json").read_bytes()==p230,"PROTOCOL_DIGEST")
    need(pre["refs"]=={"brief":BASE,"registry":pins["208"],"contract":pins["211"],"cases":pins["212"]},"PROTOCOL_PINS")
    need(set(pre["methods"].values()) >= {r["revision"] for r in pl if r["actor"]=="real_model"},"PROTOCOL_MODEL_PINS")
    data=rows(supply/"212/public.jsonl"); keys=rows(supply/"212/dev-key.jsonl")
    idx=by(data,("case_id",));oracle=by(keys,("case_id",))
    need(idx.keys()==oracle.keys(),"OPEN_ORACLE_DENOMINATOR")
    fam=defaultdict(set);rels=defaultdict(set);world_family=defaultdict(set)
    for k,v in idx.items():
        f=v["family_id"]; w=v["world_ref"]; key=oracle[k]
        need(f==key["family_id"] and v["split"]=="dev","FAMILY_IDENTITY")
        fam[f].add((v["variant"].lower(),v["language"]));rels[f].add(key["relation"]);world_family[w].add(f)
    need(len(fam)==48 and len(idx)==192 and all(x=={("a","ru"),("b","ru"),("a","uk"),("b","uk")} for x in fam.values()),"BILINGUAL_FAMILY")
    need(all(len(x)==1 for x in rels.values()) and Counter(next(iter(x)) for x in rels.values())=={"change":32,"invariant":16},"RELATION")
    need(all(len(x)==1 for x in world_family.values()),"WORLD_REUSE")
    need(frozenset(row["case_id"] for row in data).isdisjoint(row["case_id"] for row in public),"LOAD_SCOPE")
    report={"public_families":len(fam),"public_rows":len(idx),"relations":{"change":32,"invariant":16},
            "protocol_sha256":PROTOCOL,"gate":"no sample overlap with 12 loader-smoke inputs; not a common scientific comparison"}
    return {"load209":z,"negatives":tests,"data_join_limitations":probe,"scope212_230":report}

def actor_gate(supply):
    with tempfile.TemporaryDirectory(prefix="check229-live-") as t:
        root=Path(t)/"never-created"
        wrapper=('import sys,runpy\n'
                 'def no_socket(event,args):\n'
                 ' if event.startswith("socket."): raise RuntimeError("unexpected network")\n'
                 'sys.addaudithook(no_socket)\n'
                 'script=sys.argv.pop(1);sys.path.insert(0,str(__import__("pathlib").Path(script).parent));runpy.run_path(script,run_name="__main__")')
        p=run([sys.executable,"-B","-c",wrapper,str(supply/"210/journal210.py"),"live",str(root)],code=2)
        need(b"live transport disabled" in p and not root.exists(),"OPERATOR_GUARD")
        receipt=doc(supply/"210/offline-receipt.json")
        contract=doc(supply/"210/live-contract.json")
        need(contract["cloud_admission"] is False and receipt["cloud_admission"] is False and receipt["verified"]["launch_authorization"] is False,"NO_ADMISSION")
        need(all(type(receipt[k]) is int and receipt[k]==0 for k in ["real_gpu_seconds","real_remote_jobs","real_spend"]),"COST")
    return {"actual_gate_exit":2,"state_created":False,"socket_attempts":0,"external_calls":0,
            "transport":"disabled (not a live service qualification)"}

def main():
    p=argparse.ArgumentParser()
    for x in ["package","objects","supply"]:p.add_argument(x,type=Path)
    a=p.parse_args();package=a.package.resolve();supply=a.supply.resolve()
    pins,num,n_supply=bind_tree(a.objects.resolve(),package,supply)
    result=checks(package,supply,pins)
    result["operator"]=actor_gate(supply)
    result.update(candidate=SHA,parent=BASE,package_files=num,supply_files=n_supply,
                  weight_quality="unknown",release=False)
    print(json.dumps(result,sort_keys=True,indent=2))
if __name__=="__main__":main()
