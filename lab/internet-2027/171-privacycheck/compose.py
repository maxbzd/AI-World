"""Compose PINNED trees locally, stop at the first unresolved merge. Never publishes."""
import argparse
import json
import os
from pathlib import Path
import subprocess

HERE=Path(__file__).resolve().parent
# Git displays merge-conflict paths relative to its working directory.
ROOT=subprocess.check_output(["git","rev-parse","--show-toplevel"],text=True).strip()
def git(*args, check=True):
    env = dict(os.environ, GIT_AUTHOR_NAME="AI World local acceptance",GIT_AUTHOR_EMAIL="qa@invalid",
               GIT_COMMITTER_NAME="AI World local acceptance",GIT_COMMITTER_EMAIL="qa@invalid",
               GIT_AUTHOR_DATE="2026-12-01T00:00:00Z",GIT_COMMITTER_DATE="2026-12-01T00:00:00Z")
    return subprocess.run(["git","-c","http.version=HTTP/1.1",*args],text=True,capture_output=True,env=env,check=check,cwd=ROOT)

def run(fetch=False):
    pins=json.loads((HERE/"pins.json").read_text())
    base=pins["base"]; cur=base; rows=[]; paths={}
    if fetch:
        git("fetch","--no-tags","--depth=1","--filter=blob:none","origin",
            *[e["sha"]+":refs/verify171/n"+str(e["task"]) for e in pins["pins"]])
    for e in pins["pins"]:
        n=e["task"]; sha=e["sha"]
        if git("rev-parse","--verify",sha+"^{commit}").stdout.strip()!=sha: raise ValueError("missing pinned commit")
        names=git("diff","--name-only",base,sha).stdout.splitlines()
        for p in names:
            if not p.startswith(("lab/","docs/")): paths.setdefault(p,[]).append(n)
        if cur is None:
            rows.append({"n":n,"status":"not-applied-after-conflict"});continue
        result=git("merge-tree","--write-tree","--name-only","--no-messages","--merge-base="+base,cur,sha,check=False)
        if result.returncode not in (0,1): raise RuntimeError("Git could not build comparison: "+result.stderr)
        tree,*conflicts=result.stdout.strip().splitlines()
        if result.returncode:
            cur=None; rows.append({"n":n,"status":"conflict","files":conflicts})
        else:
            cur=git("commit-tree",tree,"-p",cur,"-m","Local-only QA of #"+str(n)).stdout.strip()
            rows.append({"n":n,"status":"temporary-tree","tree":tree})
    return {"base":base,"pins":pins["pins"],"order":rows,"temporary_commit":cur,
            "runtime_overlaps":{p:ns for p,ns in paths.items() if len(ns)>1},"month_accepted":False}

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--fetch",action="store_true")
    result=run(parser.parse_args().fetch)
    print(json.dumps(result,indent=2,sort_keys=True))
    raise SystemExit(0 if result["temporary_commit"] else 2)
