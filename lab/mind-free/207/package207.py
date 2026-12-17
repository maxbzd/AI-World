"""Offline binding of an independent audit receipt to the exact #202 git blob.
Does not import/execute/read outputs from the notebook, or contact a service.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

NB_PATH="lab/mind-free/202/AI-World-Mind.ipynb"
MAX=16*1024*1024
def guard(condition,reason):
    if not condition:raise ValueError(reason)
def pairs(items):
    d=dict(items);guard(len(d)==len(items),"duplicate JSON key");return d
def verify(repo, receipt, expected_receipt_sha, expected_commit):
    guard(re.fullmatch("[0-9a-f]{64}",expected_receipt_sha) and re.fullmatch("[0-9a-f]{40}",expected_commit),
          "invalid pinned SHA")
    guard(receipt.is_file() and not receipt.is_symlink() and receipt.stat().st_size<=8192,"not a bounded receipt")
    with receipt.open("rb") as f:raw=f.read(8193)
    guard(len(raw)<=8192 and hashlib.sha256(raw).hexdigest()==expected_receipt_sha,"receipt hash")
    r=json.loads(raw,object_pairs_hook=pairs)
    guard(isinstance(r,dict) and set(r)=={"issuer","commit","decision","files","model_revision","run_mode","assertions"}
          and r["issuer"]==206 and r["commit"]==expected_commit and r["decision"]=="admit"
          and r["run_mode"]=="smoke" and r["model_revision"]=="cdbee75f17c01a7cc42f958dc650907174af0554"
          and r["assertions"]==["synthetic","offline","no_secrets","no_telemetry","no_paid_calls"]
          and isinstance(r["files"],dict) and set(r["files"])=={NB_PATH},"not an independent exact admission")
    spec=expected_commit+":"+NB_PATH
    env={"PATH":os.defpath,"GIT_NO_LAZY_FETCH":"1","GIT_TERMINAL_PROMPT":"0","GIT_ALLOW_PROTOCOL":"",
         "GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":os.devnull,"GIT_NO_REPLACE_OBJECTS":"1"}
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),"cat-file",*args],env=env,stderr=subprocess.DEVNULL)
    guard(git("-t",expected_commit).strip()==b"commit" and git("-t",spec).strip()==b"blob"
          and 0<int(git("-s",spec))<=MAX,"unavailable or oversized notebook")
    blob=git("blob",spec)
    guard(len(blob)<=MAX and hashlib.sha256(blob).hexdigest()==r["files"][NB_PATH],"input hash")
    n=json.loads(blob,object_pairs_hook=pairs);guard(n.get("nbformat")==4 and isinstance(n.get("cells"),list),"format")
    return {"commit":expected_commit,"notebook_sha256":r["files"][NB_PATH],"checked_admission_sha256":expected_receipt_sha,
            "live_launch_enabled":False,"mode":"smoke"}
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("repo","receipt","independently_pinned_receipt_sha256","independently_pinned_commit"):p.add_argument(n)
    a=p.parse_args()
    try:print(json.dumps(verify(Path(a.repo),Path(a.receipt),a.independently_pinned_receipt_sha256,
                               a.independently_pinned_commit),sort_keys=True))
    except (ValueError,KeyError,TypeError,OSError,subprocess.CalledProcessError) as e:p.exit(2,f"refused: {e}\n")
