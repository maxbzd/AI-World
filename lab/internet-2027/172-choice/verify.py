"""Check both sides of every pair. Refuse empty, duplicated, or partial evidence."""
import argparse, collections, json, math
from pathlib import Path

def read(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()]

def summarize(rows, seeds):
    expected={(s,m,k,v) for s in seeds for m in ("Rules","Model","Hybrid")
              for k in ("permute","hidden","time","work","advice") for v in (False,True)}
    keyed={(r["seed"],r["mode"],r["case"],r["variant"]):r for r in rows}
    assert len(rows)==len(expected) and expected==set(keyed), "wrong matrix"
    result={}
    for m in ("Rules","Model","Hybrid"):
        changed, effects, elapsed, used, fallback, outcomes = collections.Counter(),0,[],0,0,collections.Counter()
        answered=replaced=0
        for s in seeds:
            for k in ("permute","hidden","time","work","advice"):
                a,b=(keyed[s,m,k,v] for v in (False,True))
                assert a["before"]==b["before"]
                different=a["effect"]!=b["effect"]
                changed[k]+=int(different)
                if k=="permute":assert not different and a["after"]==b["after"]
                if k in ("work","time"):assert b["effect"] is None and b["before"]==b["after"]
                if k=="hidden" and a["effect"] is not None:assert b["effect"]!=a["effect"]
                for r in (a,b):
                    d=r["choice"]
                    assert r["reopened"] and len(d["shortlist"])<=3
                    if r["effect"] is not None:
                        assert d["outcome"]=={"Use":r["effect"]} and r["before"]!=r["after"]
                        effects+=1
                    else:
                        assert not isinstance(d["outcome"],dict), "proposed action lacked a confirmed native effect"
                        assert r["before"]==r["after"]
                    answered+=d["model_answered"];replaced+=d["model_answered"] and d["fallback"]
                    used+=d["model_asked"]
                    fallback+=d["fallback"]
                    outcomes[str(d["outcome"]) if not isinstance(d["outcome"],dict) else "Use"]+=1
                    elapsed.append(r["decide_ns"]/1000)
        n=len(elapsed);elapsed.sort()
        result[m]={"contexts":n,"confirmed":effects,"changed_effect_pairs":dict(changed),
                   "model_asked":used,"returned_answers":answered,"returned_answers_replaced":replaced,"all_fallbacks":fallback,"outcomes":dict(outcomes),
                   "p50_us":round(elapsed[math.ceil(n*.50)-1],2),"p95_us":round(elapsed[math.ceil(n*.95)-1],2)}
    result["model_changes_vs_rules"]={m:sum(keyed[s,m,k,v]["effect"]!=keyed[s,"Rules",k,v]["effect"]
                for s in seeds for k in ("permute","hidden","time","work","advice") for v in (False,True)) for m in ("Model","Hybrid")}
    return result
def weekly(rows):
    keyed={(r["seed"],r["mode"],r["split"]):r for r in rows}
    assert len(rows)==18 and len(keyed)==18
    ret=[]
    for s in range(6001,6004):
        for m in (None,"Rules","Hybrid"):
            a,b=(keyed[s,m,v] for v in (False,True))
            assert all(a[k]==b[k] for k in ("events","digest","committed")), "restart changed the native run"
            if m is None:assert not a["committed"]
            ret.append(a)
    return ret
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("split",choices=["pilot","holdout","fresh","weekly"])
    parser.add_argument("file")
    args=parser.parse_args()
    data=read(args.file)
    print(json.dumps(weekly(data) if args.split=="weekly" else summarize(data,{"pilot":range(1,17),"holdout":range(2001,2021),"fresh":range(4001,4021)}[args.split]),indent=2,ensure_ascii=False))
