#!/usr/bin/env python3
"""POSIX native interruption test. Only terminates the process group this test starts."""
import argparse
import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

def stop_then_resume(entry,binary,base):
    output=base/"result"
    cmd=[sys.executable,str(entry),"play","--output",str(output),"--binary",str(binary),"--seed","68419"]
    proc=subprocess.Popen([*cmd,"--days","365"],start_new_session=True,
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    interrupted=False
    try:
        stop=time.monotonic()+15
        while time.monotonic()<stop and proc.poll() is None:
            matches=list(base.glob(".offline-*/result/world.sqlite"))
            if matches:
                try:
                    db=sqlite3.connect(matches[0].resolve().as_uri()+"?mode=ro",uri=True,timeout=0.05)
                    try:
                        ready=db.execute("SELECT COUNT(*) FROM events WHERE kind='portrait'").fetchone()[0]
                    finally:
                        db.close()
                    if ready:
                        os.killpg(proc.pid,signal.SIGKILL)
                        interrupted=True
                        break
                except sqlite3.Error:
                    pass
            time.sleep(0.015)
    finally:
        if proc.poll() is None: os.killpg(proc.pid,signal.SIGKILL)
        proc.wait()
    if not interrupted or output.exists(): raise RuntimeError("no validated pre-publish interruption")
    old_stages=len(list(base.glob(".offline-*")))
    successful=subprocess.run(cmd,check=True,capture_output=True,text=True)
    receipt=json.loads(successful.stdout)
    resumed=json.loads(subprocess.run([sys.executable,str(entry),"read","--world",str(output/"world.sqlite")],
                                    check=True,capture_output=True,text=True).stdout)
    assert receipt["world"]==resumed["world"] and receipt["hero"]["id"]==13 and receipt["world"]["event_counts"]["portrait"]==1
    return {"sigkill_seen":proc.returncode==-signal.SIGKILL,"published_at_interruption":False,
            "orphan_private_staging_dirs":old_stages,"retry_same_destination":"ok","portrait_count":1,
            "readback_matches":True,"days_completed":receipt["days"]}

if __name__=="__main__":
    ap=argparse.ArgumentParser(); ap.add_argument("--binary",type=Path,required=True)
    ap.add_argument("--entry",type=Path,default=Path(__file__).resolve().parents[3]/"scripts/offline_world.py")
    a=ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="offline184-interrupt-") as d:
        print(json.dumps(stop_then_resume(a.entry,a.binary,Path(d)),sort_keys=True))
