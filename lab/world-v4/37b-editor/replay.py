"""Reconstruct each prompt from real R6, replay local answers, score honestly."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import json
from math import ceil
import statistics

from experiment import HERE, corpus, digest, dump, payload_for, read, request, send, source, studio

DATA=HERE/"data"
PHASES=("preflight","control","prototype","test","test-lean","test-map","prototype-interrupted","control-interrupted","prototype-map","control-map")
def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

def records(phase, data=DATA):
    rows=lines(data/(phase+".jsonl"))
    meta=json.loads((data/(phase+".manifest")).read_text(encoding="utf-8"))
    assert meta["cases"]==digest(corpus())
    planned=meta["requests"]
    if phase=="prototype-interrupted":
        assert len(rows)==2 and len(planned)==12
        planned=planned[:len(rows)]
    assert planned==[[r["id"],r["arm"],r["input_hash"]] for r in rows],phase
    original=phase.split("-")[0]
    if original!=phase:
        assert meta==json.loads((data/(original+".manifest")).read_text(encoding="utf-8")),phase
    if original=="test":
        want=[(k,"C") for k in corpus() if k[0] in "CEX"]
    else:
        arms="CL" if original=="prototype" else "AB"
        want=[(k,a) for k in corpus() if k[0] in "DP" for a in arms]
    if phase=="prototype-interrupted":
        want=[("D01","C"),("D01","L")]
    assert sorted((r["id"],r["arm"]) for r in rows)==sorted(want)
    for r in rows:
        assert sum(k in r for k in ("error","local_rule","finish"))==1
        if "finish" in r:
            assert r["finish"] in ("length","stop")
            assert r["ms"]>=0 and len(r["tokens"])==2
            assert r["tokens"][1]<=((400 if r["arm"]=="L" else 240)
                  if corpus()[r["id"]]["scope"] else (3000 if r["arm"]=="L" else 1800))
    return rows

def has(card,key,value):
    for part in key.split("."):
        if not isinstance(card,dict) or part not in card:
            return False
        card=card[part]
    return card==value and (isinstance(card,bool) == isinstance(value,bool))

def assess(case, initial, code, result):
    """No score for a question, unchanged value, empty field, or rejected data."""
    if code!=200:
        return "refused"
    if case["scope"]:
        changes=result.get("changes")
        if not changes:
            return "question"
        if set(changes)!={case["scope"]}:
            return "scope_violation"
        if read(initial,case["scope"])==changes[case["scope"]]:
            return "noop"
        # Edit keys are *flat* paths, including those containing dots.
        if not case["expected"] or not all(k in changes and changes[k]==v and
                isinstance(changes[k],bool)==isinstance(v,bool)
                for k,v in case["expected"].items()):
            return "incorrect"
    else:
        p=result.get("person")
        if not p:
            return "question"
        if not case["expected"] or not all(has(p,k,v) for k,v in case["expected"].items()):
            return "incorrect"
        if case["stem"] not in dump(p["portrait"]).lower():
            return "missed_motif"
    return "exact"

def replay(app, row):
    key,arm=row["id"],row["arm"]
    case=corpus()[key]
    prompt=payload_for(app,key,arm)
    assert digest(prompt)==row["input_hash"],("input changed",key,arm)
    record={"id":key,"arm":arm,"route":"rule" if prompt is None else "model"}
    if "error" in row:
        return dict(record,outcome=row["error"],calls=1)
    path,params=request(app,case,arm)
    code,output=send(app,path,params,lambda _:row)
    n=len(app.model.sent)
    assert n==int(prompt is not None)==int(not row.get("local_rule",False)),(key,n)
    if code==200:
        assert output["calls"]==n
    kind=assess(case,source(app),code,output)
    if row.get("finish")=="length":
        assert code==502
        kind="length"
    if key.startswith("X"):
        assert kind in ("refused","question") and n==0
    record.update(status=code,calls=n,outcome=kind)
    if code!=200:
        record["reason"]=output["error"].split("Черновик не изменён. ")[-1][:180]
    elif case["scope"]:
        record["changes"]=output["changes"]
    elif output.get("person"):
        record["card_hash"]=digest(output["person"])
    return record

def summarize(rows, scores):
    assert len(rows)==len(scores)
    assert [(r["id"],r["arm"]) for r in rows]==[(r["id"],r["arm"]) for r in scores]
    values=[r["ms"] for r in rows if "ms" in r]
    tt=[r["tokens"] for r in rows if "tokens" in r]
    result=dict(total=len(rows),outcomes=dict(sorted(Counter(r["outcome"] for r in scores).items())),
                calls=sum(r["calls"] for r in scores),local=sum(r["route"]=="rule" for r in scores),
                tokens=[sum(x) for x in zip(*tt)] if tt else None)
    result.update(received=len(tt),over_120s=sum(t>120000 for t in values))
    if values:
        result.update(p50_ms=statistics.median(values),p95_ms=sorted(values)[ceil(len(values)*.95)-1],
                      request_ms=sum(values))
    return result

def report(groups):
    result={}
    for phase,rows,scores in groups:
        for family,arm in sorted(set((r["id"][0],r["arm"]) for r in rows)):
            subset=[(r,s) for r,s in zip(rows,scores,strict=True) if (r["id"][0],r["arm"])==(family,arm)]
            result[".".join((phase,family,arm))]=summarize(*zip(*subset))
    return result

def self_test():
    case=corpus()["E01"]
    current={"age":30}
    def check(x,want):
        assert assess(case,current,200,{"changes":x})==want
    check({},"question")
    check({"age":46},"exact")
    check({"age":36},"incorrect")
    check({"age":30},"noop")
    check({"age":46,"cash":0},"scope_violation")
    assert assess(case,current,502,{"changes":{"age":46}})=="refused"
    assert not has({},"profession",None) and has({"profession":None},"profession",None)
    assert not has({"age":True},"age",1)
    assert has({"occupation":{"schedule":"shifts"}},"occupation.schedule","shifts")
    assert assess(corpus()["C01"],current,200,{"person":{"name":"Лидия Нотная","age":47,
           "city":"kyiv","portrait":{"biography":"Мимо"}}})=="missed_motif"

def main():
    if not __debug__:
        raise SystemExit("Не отключайте проверки Python (-O)")
    parser=ArgumentParser()
    parser.add_argument("exe",type=Path)
    parser.add_argument("--data",type=Path,default=DATA)
    parser.add_argument("--out",type=Path,help="Save recalculated rows outside checked-in data")
    parser.add_argument("--phase",choices=PHASES,action="append")
    args=parser.parse_args()
    self_test()
    groups=[]
    if args.out:
        args.out.mkdir(exist_ok=True,parents=True)
    with studio(args.exe) as app:
        for phase in args.phase or PHASES:
            rows=records(phase,args.data)
            scores=[replay(app,r) for r in rows]
            path=phase+".replay"
            if args.out:
                (args.out/path).write_text("".join(dump(row)+"\n" for row in scores),encoding="utf-8")
            else:
                assert lines(args.data/path)==scores,phase
            groups.append((phase,rows,scores))
    summary=report(groups)
    if not args.phase:
        if args.out:
            (args.out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        else:
            assert json.loads((args.data/"summary.json").read_text(encoding="utf-8"))==summary
    for k,v in summary.items():
        print(k,dump(v))

if __name__=="__main__":
    main()
