#!/usr/bin/env python3
"""Run with explicit, separate checkouts/exports at the pinned dependency SHAs; no network."""
import argparse
import importlib.util
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

SYNTHETIC=("Ирина Верба, 32 года. Она — помощница кассира. Оклад: 14000. График: смены. "
           "Любит лепку. Ограничение: без монетизации. Хочет научиться игре на скрипке.")
ENTRY=Path(__file__).resolve().parents[3]/"scripts/offline_world.py"
def run(a,**kw):
    return subprocess.run(a,check=True,capture_output=True,text=True,**kw).stdout

def main(a):
    sys.path.insert(0,str(a.author/"lab/world-v6/62-author"))
    from author62 import build
    sys.path.insert(0,str(a.adapter/"lab/world-v6/63-adapter"))
    from corpus import vote
    card=build({"description":SYNTHETIC,"date":"2019-01-01","mode":"rules"})["card"]
    vote_result=vote(SYNTHETIC)
    voicefile=a.voice/"app/ui/voice-review.js"
    js="import {readFileSync} from 'node:fs';const src=readFileSync(process.argv[1]);"+\
       "const m=await import('data:text/javascript;base64,'+src.toString('base64'));"+\
       "console.log(JSON.stringify(m.inspectSpeech(process.argv[2]).map(x=>x.kind)));"
    marks=json.loads(run(["node","--input-type=module","-e",js,str(voicefile),SYNTHETIC]))
    assert {"age","neg"}.issubset(marks)
    with tempfile.TemporaryDirectory(prefix="offline184-joint-") as d:
        out=Path(d)/"world"
        receipt=json.loads(run([sys.executable,str(ENTRY),"play","--output",str(out),"--binary",str(a.binary),
             "--profile","rules","--seed","68419","--hero",card["name"],"--age",str(card["age"]),
             "--sex",card["sex"],"--about",card["portrait"]["biography"]]))
        c=sqlite3.connect((out/"world.sqlite").resolve().as_uri()+"?mode=ro",uri=True)
        try:
            born= json.loads(c.execute("SELECT payload FROM events WHERE seq=?",(receipt["hero"]["born_seq"],)).fetchone()[0])
            assert born["name"]==card["name"] and born["sex"].lower()==card["sex"] and born["real"] is False
            assert int((0-born["born"])/525960)==card["age"]
            call=c.execute("SELECT request,model FROM llm_calls WHERE kind='character'").fetchone()
            assert json.loads(call[0])["about"]==card["portrait"]["biography"] and call[1]=="mock-v1"
            assert receipt["hero"]["portrait_seq"] and receipt["new_events"]>0
        finally:
            c.close()
    return {"62":"rules card: name, age, sex and biography submitted to real core; not full Studio card import",
        "63_rule_vote_not_applied":vote_result,"74_reviewed_text_only":marks,"asr_ran":False,
        "born_seq":receipt["hero"]["born_seq"],"portrait_seq":receipt["hero"]["portrait_seq"],
        "new_events":receipt["new_events"],"generation":"mock-v1","model_calls":0}
if __name__=="__main__":
    ap=argparse.ArgumentParser()
    for key in ("binary","author","adapter","voice"): ap.add_argument("--"+key,type=Path,required=True)
    print(json.dumps(main(ap.parse_args()),ensure_ascii=False))
