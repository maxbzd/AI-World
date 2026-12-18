"""Capture reproducible, explicitly labelled, synthetic source artifacts and fresh observations."""
from pathlib import Path
import json, subprocess, argparse, os
from native import PINS,project_account,test_names
from world import need,dump
def get(repo,k,path):
    raw=subprocess.check_output(["git","-C",repo,"show",PINS[k]+":"+path],env=dict(os.environ,GIT_NO_LAZY_FETCH="1",GIT_TERMINAL_PROMPT="0"))
    return raw.decode("utf-8")
def capture(repo,live):
    pub_a=json.loads(get(repo,"81","lab/world-v7-social/81-core/contract.json"))
    pub_n=json.loads(get(repo,"112","lab/internet-2027/112-sources/measured/trace.json"))
    rec=[json.loads(s) for s in get(repo,"104","lab/internet-2027/104-forms/evidence/clean-recovery.jsonl").splitlines()]
    e={"recorded_account":project_account(pub_a),"recorded_news":pub_n,"recorded_forms":rec}
    if (live/"native.json").exists():
        v=json.loads((live/"native.json").read_bytes());e.update(fresh_account=v["account"],forms=v["forms"],boundaries=v["boundaries"],fresh_news=v["trace"],news_result=v["news"])
    else:
        for k,f in [("forms","forms.txt"),("boundaries","boundaries.txt")]:
            if (live/f).exists() and (live/f).stat().st_size:e[k]=test_names((live/f).read_text())
        if (live/"account.json").exists() and (live/"account.json").stat().st_size:
            e["fresh_account"]=project_account(json.loads((live/"account.json").read_bytes()))
        if (live/"news.json").exists() and (live/"news.json").stat().st_size:
            e["news_result"]=json.loads((live/"news.json").read_bytes())["result"]
            trace=live/"news/219001-a/trace.json";need(trace.read_bytes()==(live/"news/219001-aa/trace.json").read_bytes(),"repeat disagreement")
            e["fresh_news"]=json.loads(trace.read_bytes())
    return e
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("repo",type=Path);p.add_argument("live",type=Path);p.add_argument("dest",type=Path);a=p.parse_args()
    a.dest.write_text(dump(capture(a.repo,a.live))+"\n")

