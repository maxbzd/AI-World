"""Separate implementation: recount from raw synthetic key/decks + sealed ballots. No blind_kit import."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

def checksum(obj):
    s=json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
    return hashlib.sha256(s.encode()).hexdigest()

def require(value):
    if not value: raise ValueError("raw-record or commitment mismatch")

def calculate(key, decks, locks, anchors):
    require(checksum(key)==anchors["key"])
    n=len(key["source"]["cases"])
    ballots=[]
    m=[]
    for idx,name in enumerate(("one","two","three")):
        d,v=decks[idx],locks[idx]
        require(checksum(v)==anchors[name] and checksum(d)==v["deck"])
        cards={r["ticket"]:r for r in d["cards"]}
        votes={r["ticket"]:r["choice"] for r in v["votes"]}
        require(set(cards)==set(votes) and len(cards)==len(d["cards"])==len(v["votes"]))
        result={}
        used=set()
        for entry in key["schedule"][name]:
            token=entry["ticket"]; i=entry["case"]; mirror=entry["mirror"]
            if token not in cards:
                require(name=="three");continue
            used.add(token)
            src=key["source"]["cases"][i]
            left=entry["left"];right={"a":"b","b":"a"}[left]
            require(cards[token]=={"ticket":token,"observation":src["observation"],"left":src["answers"][left]["text"],"right":src["answers"][right]["text"]})
            result[i,mirror]={"left":left,"right":right,"tie":"tie","both_bad":"both_bad","decline":"decline"}[votes[token]]
        require(used==set(cards))
        if idx<2: require(len(result)==2*n)
        ballots.append(result)
        if idx<2: m.append(sum(result[i,0]==result[i,1] for i in range(n)))
    one,two,three=ballots
    disagreements={i for i in range(n) if one[i,0]!=two[i,0]}
    require(set(three)=={(i,0) for i in disagreements})
    rows=[]
    for i,c in enumerate(key["source"]["cases"]):
        a,b,t=one[i,0],two[i,0],three.get((i,0))
        j=Counter(x for x in [a,b,t] if x is not None)
        verdict=a if a==b else next((s for s,num in j.items() if s!="decline" and num>=2),"unresolved")
        rows.append(dict(case_id=c["case_id"],section=c["section"],one=a,two=b,three=t,verdict=verdict))
    return dict(rows=rows,mirror_consistent=dict(zip(("one","two"),m)),disputes=len(disagreements),primary_agreements=n-len(disagreements))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("workspace",type=Path);parser.add_argument("anchors",type=Path)
    a=parser.parse_args()
    try:
        get=lambda filename:json.loads((a.workspace/filename).read_text(encoding="utf8"))
        result=calculate(get("keeper.json"),[get("deck"+n+".json") for n in "123"],
                         [get("sealed"+n+".json") for n in "123"],json.loads(a.anchors.read_text()))
        print(json.dumps(result,sort_keys=True,ensure_ascii=False))
    except (ValueError,KeyError,TypeError,OSError) as exc:
        parser.exit(2,"recount rejected: "+str(exc)+"\n")
