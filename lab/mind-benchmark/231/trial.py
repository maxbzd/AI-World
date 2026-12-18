"""Open, invented ballots only; follow actual CLI across separate file boundaries."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
import blind_kit as bk
from recount import calculate

ROOT=Path(__file__).resolve().parent
# Invented choices by fixture case, not assessments of answers.
VOTES=[("a","a","b","both_bad","tie","decline","a","b"),
       ("a","b","b","both_bad","tie","decline","b","tie"),
       ("b","a","a","tie","decline","decline","decline","both_bad")]

def votes(k,role,d,answers):
    maps={z["ticket"]:z for z in k["schedule"][role]}
    rows=[]
    for c in d["cards"]:
        t=maps[c["ticket"]];i=t["case"];value=answers[i]
        # One intentionally inconsistent mirror (not a new vote).
        if t["mirror"] and role=="two" and i==0: value="b"
        choice=("left" if value==t["left"] else "right") if value in ("a","b") else value
        rows.append(dict(ticket=c["ticket"],choice=choice))
    return {"deck":bk.digest(d),"votes":rows}

def run(tmp, negative=False):
    def cmd(program,args,expect=0):
        done=subprocess.run([sys.executable,"-B",str(ROOT/program),*map(str,args)],cwd=tmp,
                            capture_output=True,text=True,encoding="utf8")
        if done.returncode!=expect: raise RuntimeError((program,done.returncode,done.stderr))
        return done.stdout.strip()
    def kit(*args,expect=0):return cmd("blind_kit.py",args,expect)
    get=lambda f:bk.read(tmp/f)
    receipts=json.loads(kit("prepare",ROOT/"fixture.json","keeper.json","deck1.json","deck2.json"));h=receipts["key"]
    k=get("keeper.json")
    # Red before any vote: no partial reveal or report on disk.
    kit("reveal","keeper.json",h,"sealed1.json","unknown","sealed2.json","unknown","sealed3.json","unknown","score.json",expect=2)
    if (tmp/"score.json").exists():raise RuntimeError("premature report")
    if negative: return 2
    anchors={"key":h}; hashed=[]
    for idx,r in enumerate(bk.ROLES,1):
        if idx==3:
            receipts["three"]=kit("panel","keeper.json",h,"sealed1.json",hashed[0],"sealed2.json",hashed[1],"deck3.json")
        d=get(f"deck{idx}.json")
        kit("render",f"deck{idx}.json",receipts[r])
        kit("blank",f"deck{idx}.json",receipts[r],f"blank{idx}.json")
        bk.write(tmp/f"filled{idx}.json",votes(k,r,d,VOTES[idx-1]))
        hv=kit("lock",f"deck{idx}.json",receipts[r],f"filled{idx}.json",f"sealed{idx}.json")
        anchors[r]=hv;hashed.append(hv)
    # Mutation: internally consistent re-seal, independent original digest unchanged.
    corrupted=get("sealed1.json")
    corrupted["votes"][0]["choice"]="tie" if corrupted["votes"][0]["choice"]!="tie" else "decline"
    bk.write(tmp/"changed.json",corrupted)
    kit("reveal","keeper.json",h,"changed.json",hashed[0],"sealed2.json",hashed[1],
        "sealed3.json",hashed[2],"wrong.json",expect=2)
    kit("reveal","keeper.json",h,"sealed1.json",hashed[0],"sealed2.json",hashed[1],
        "sealed3.json",hashed[2],"score.json")
    score=get("score.json")
    bk.write(tmp/"anchors.json",anchors)
    repeat=json.loads(cmd("recount.py",[tmp,tmp/"anchors.json"]))
    if repeat!={k:score[k] for k in repeat}:raise RuntimeError("independent algorithm disagrees")
    # Orientation statistics use actual randomized order and can vary; never freeze keys to force a result.
    assert sum(score["primary_position_choices"].values())==16
    return {"stage":"synthetic_role_rehearsal","planned_cases":8,"primary_ballots":32,
            "mirror_rows":16,"third_ballots":score["disputes"],"primary_agreement":score["primary_agreements"],
            "cohen_kappa_including_decline":score["cohen_kappa_including_decline"],
            "agreement_table":score["matrix"],"mirror_consistent":score["mirror_consistent"],
            "choices_by_length":score["primary_length_choices_codepoints"],
            "verdict_counts":dict(sorted(Counter(r["verdict"] for r in score["rows"]).items())),
            "recount_matched":True,"people":0,"new_model_outputs":0,"spend":0}

if __name__=="__main__":
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as td:
        ans=run(Path(td),sys.argv[1:]==["--negative"])
    if ans==2:
        print("Expected: no frozen primary ballots, no reveal.");sys.exit(2)
    print(json.dumps(ans,sort_keys=True,ensure_ascii=False,indent=2))
