#!/usr/bin/env python3
"""Fresh native runs. Linux peak RSS is max single-process RSS, not a sum. No fixture inference."""
import argparse
import hashlib
import json
import os
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import importlib.util

ROOT=Path(__file__).resolve().parents[3]
ENTRY=ROOT/"scripts/offline_world.py"
sp=importlib.util.spec_from_file_location("offline184",ENTRY)
o=importlib.util.module_from_spec(sp); sp.loader.exec_module(o)


def run(args, **kw):
    r=subprocess.run([str(v) for v in args],capture_output=True,timeout=1800,**kw)
    if r.returncode:
        raise RuntimeError(str(args[1:3])+" returned "+str(r.returncode)+": "+r.stderr.decode("utf-8","replace")[-500:])
    return r.stdout


def journal(file):
    import contextlib
    h=hashlib.sha256()
    with contextlib.closing(o.db_open(file)) as db:
        for row in db.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"):
            h.update(json.dumps(row,ensure_ascii=False,separators=(",",":")).encode()+b"\n")
    return h.hexdigest()


def measure(binary,pack,seed,days,work):
    dest=work/"candidate"; stock=work/"stock.sqlite"; args=[sys.executable,ENTRY,"play","--binary",binary,
        "--pack",pack,"--seed",seed,"--residents",12,"--days",days,"--output",dest]
    # Compare the same official commands, flags, character text, seed and pack.
    common=["--db",stock,"--pack",pack]
    run([binary,"new",*common,"--seed",seed,"--residents",12])
    run([binary,"add-person",*common,"--name","Мира Ветрова","--sex","female","--age",29,"--invented","--about",
         "Вымышленная жительница: рисует и хочет открыть мастерскую.","--mind","mock"])
    start=time.perf_counter()
    run([binary,"run",*common,"--days",days,"--parallel",0,"--mind","mock"])
    stock_day=(time.perf_counter()-start)*1000/days
    # wait4 supplies this launch's own peak, not a stale RUSAGE_CHILDREN high-water mark.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start=time.perf_counter()
        proc=subprocess.Popen([str(v) for v in args],stdout=out,stderr=err)
        _,status,usage=os.wait4(proc.pid,0); proc.returncode=os.waitstatus_to_exitcode(status)
        wall=(time.perf_counter()-start)*1000
        if proc.returncode:
            err.seek(0); raise RuntimeError(err.read().decode("utf-8","replace"))
        out.seek(0); candidate=json.load(out)
    file=dest/"world.sqlite"
    reopened=json.loads(run([sys.executable,ENTRY,"read","--world",file]))
    before=journal(file)
    dup=subprocess.run([str(v) for v in args],capture_output=True)
    if dup.returncode!=2 or journal(file)!=before: raise RuntimeError("duplicate run changed original")
    if reopened!={"world":candidate["world"],"reading":candidate["reading"]}: raise RuntimeError("restart mismatch")
    if before!=journal(stock): raise RuntimeError("stock/candidate event rows differ")
    # Independently select the source row in SQL; do not merely compare two reports
    # implemented by the same function. Native event sequence need not order game time.
    import contextlib
    with contextlib.closing(o.db_open(file)) as db:
        expected=db.execute("""
            SELECT seq,t FROM events
            WHERE kind='action_resolved'
              AND EXISTS(SELECT 1 FROM json_each(events.payload,'$.actions') a
                         WHERE json_type(a.value,'$.ok')='true')
            ORDER BY t DESC,seq DESC LIMIT 1
        """).fetchone()
    expected_last={"seq":expected[0],"at_minute":expected[1]} if expected else None
    w=candidate["world"]
    if w["last_carried_out"]!=expected_last:
        raise RuntimeError("wrong latest successful event: "+str((w["last_carried_out"],expected_last)))
    if expected_last is not None:
        marker=f"№{expected_last['seq']}, минута {expected_last['at_minute']}"
        if not all(marker in candidate["reading"][k] for k in ("comment","retelling")):
            raise RuntimeError("source row reference absent from owner reading")
    if not (candidate["hero"]["born_seq"]<candidate["hero"]["portrait_seq"] and
            candidate["new_events"]>0 and candidate["model_completions"]==0 and
            sum(w["reflection_sources"].values())==w["event_counts"].get("reflected",0)):
        raise RuntimeError("missing evidence or wrong attribution")
    return {"seed":seed,"days":days,"native_sha256":candidate["native_sha256"],"journal_sha256":before,
        "stock_equals_candidate":True,"reopen_equals":True,"duplicate_refused":True,
        "stock_native_day_ms":round(stock_day,2),"candidate_native_day_ms":round(candidate["native_day_ms"],2),
        "whole_session_ms":round(wall,2),"peak_single_process_kib_linux":usage.ru_maxrss,
        "hero":candidate["hero"],"actions":w["actions_carried_out"],"reflections":w["reflection_sources"],
        "new_events":candidate["new_events"],"reading":candidate["reading"],"latest_successful_event_sql":expected_last,
        "latest_event_and_reading_verified":True,"model_calls":0,
        "external_api_cost":candidate["provider_charge"],"vram_bytes":None}


if __name__=="__main__":
    ap=argparse.ArgumentParser(); ap.add_argument("--binary",type=Path,required=True)
    ap.add_argument("--pack",type=Path,default=ROOT/"data/world/kyiv-2019")
    ap.add_argument("--seed",action="append",type=int,required=True); ap.add_argument("--days",default=1,type=int)
    a=ap.parse_args()
    for seed in a.seed:
        with tempfile.TemporaryDirectory(prefix="aiw184-evidence-") as td:
            print(json.dumps(measure(a.binary.resolve(),a.pack.resolve(),seed,a.days,Path(td)),ensure_ascii=False),flush=True)
