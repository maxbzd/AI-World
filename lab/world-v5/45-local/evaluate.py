"""Offline scorecard. Replay saved answers through an actual desktop build."""
import argparse
from collections import Counter
from copy import deepcopy
import json
import re
from math import ceil
from pathlib import Path
from time import perf_counter_ns

from cases import HOLDOUT, EDITS, UNCLEAR, prompt
from dossier import assemble, plan, leaves, wire, revise, diff, digest, supporting
from facts import outline
from scenes import generate
from selector import select
from sketches import CHOICES
from studio import HERE, studio, replay
from transfer import bind


def rows(path):
    return [json.loads(x) for x in path.read_text(encoding="utf8").splitlines()]


def summary(numbers):
    values = sorted(numbers)
    return {str(p):values[ceil(len(values)*p/100)-1] for p in (50,95)}


def matches(card, i):
    name, age, role, field, wage, aim, _ = HOLDOUT[i]
    oracle = {"name":name, "age":age, "profession":role, "occupation.field":field,
              "occupation.schedule":("shifts","full_time","part_time")[i % 3],
              "wage":wage, "sex":("female","male")[i % 2], "city":"kyiv", "district":"podilskyi",
              "cash":3100+13*i, "portrait.goals.long_term":[aim]}
    flat = leaves(card)
    return sum(flat.get(k)==v for k,v in oracle.items())


def check_record(r):
    i = r["index"]
    seed = 45000 + i * 100
    f = plan(prompt(i))
    original = list(r["calls"])
    if r["arm"] == "B":
        def ask(body):
            row = original.pop(0)
            assert digest(dict(body,model="author45")) == row["sha"]
            return {k:v for k,v in row.items() if k not in ("attempt","block","problem")}
        parts, log = generate(ask,outline(f),seed)
        # Fixed supporting motif for the non-selected traits in the free-prose arm.
        picks = supporting(seed)
        card = assemble(f,picks,seed,parts) if len(parts)==2 else None
    else:
        def ask(text, number):
            import hashlib
            row = original.pop(0)
            assert hashlib.sha256(text.encode()).hexdigest()==row["sha"]
            return {k:v for k,v in row.items() if k not in ("attempt","block","problem")}
        if r["arm"] == "swap":
            f["goal"] = HOLDOUT[(i+9)%20][5]
        picks, log = select(ask,outline(f),seed)
        assert picks==r["picks"]
        card = assemble(f,picks,seed) if len(picks)==2 else None
    assert log==r["calls"] and not original
    return card


def repeated_windows(texts):
    """Count positions whose four-word sequence also occurs in a DIFFERENT story."""
    windows=[]
    for text in texts:
        words=re.findall("[а-яёіїє]+",text.casefold())
        windows.append([tuple(words[i:i+4]) for i in range(len(words)-3)])
    counts=Counter(v for group in windows for v in set(group))
    return {"shared":sum(counts[v]>1 for group in windows for v in group),
            "total":sum(len(group) for group in windows)}


def scores(app, cohort):
    arm = cohort[0]["arm"]
    all_calls = [x for r in cohort for x in r["calls"]]
    times = [r["ms"] for r in cohort]
    peaks = [x.get("peak_mib") or x.get("children_peak_mib") or 0 for x in all_calls]
    stats = dict(total=len(cohort),calls=len(all_calls),
                 token_out=sum(x["tokens"][1] for x in all_calls if x.get("tokens")),
                 errors=sum(bool(x.get("error")) for x in all_calls),
                 bad_blocks=sum(bool(x.get("problem")) for x in all_calls),
                 ms=summary(times), peak_mib=max(peaks))
    first, final, exact, anchored = [],[],0,[]
    codes, reasons = Counter(),{}
    scenes = []
    for r in cohort:
        i = r["index"]
        if arm=="A":
            x, = r["calls"]
            req, code, reply = replay(app,prompt(i),x.get("text",""),x.get("finish","length"))
            assert digest(dict(req,model="author45",seed=45000+100*i,max_tokens=1800)) == x["sha"]
            if code != 200 or not reply.get("person"):
                codes[code]+=1
                reasons[i] = reply.get("error","уточнение")[:150]
                continue
            result = reply["person"]
        else:
            card = check_record(r)
            if not card:
                reasons[i] = "нет сцены"
                continue
            _, code, reply = replay(app,prompt(i),wire(card))
            if code!=200:
                codes[code]+=1
                reasons[i] = reply.get("error","")[:150]
                continue
            result = reply["person"]
            assert result==bind(card,app.data), "R6 изменила одно или несколько значений"
            if arm=="B":
                raw = " ".join(x["text"] for x in r["calls"] if not x["problem"])
                scenes.append(raw)
                if HOLDOUT[i][-1] in raw.casefold():
                    anchored.append(i)
            else:
                scenes.append(card["portrait"]["history"]["childhood"]+" "+CHOICES[r["picks"]["choice"]][1])
        codes[code]+=1
        ok = matches(result,i)
        exact += ok
        if ok==11:
            final.append(i)
            if not any(x.get("attempt") for x in r["calls"]):
                first.append(i)
    stats.update(first=first,final=final,correct_fields=exact,http=dict(codes),refused=reasons)
    if scenes:
        stats["windows"] = repeated_windows(scenes)
    stats["initial_call_ms"] = summary([sum(x["ms"] for x in r["calls"] if not x.get("attempt")) for r in cohort])
    if arm=="B":
        stats["anchor_in_either_scene"] = anchored
    return stats


def changes(app):
    # Independent fictional fixture, one isolated modification per item.
    f = plan("Лада Кипень, 30 лет. Пол: женский; работа: помощница бутафора; оклад: 12000; цель: украсить двор")
    card = assemble(f,{"memory":4,"choice":3},58609)
    base = deepcopy(card)
    corrected, hidden, times, passed = [],0,[],0
    for i,(text,key,value) in enumerate(EDITS):
        t = perf_counter_ns()
        try:
            result, _ = revise(card,text,(),f)
        except ValueError:
            continue
        times.append((perf_counter_ns()-t)//1000)
        assert card==base
        delta = diff(card,result)
        if len(delta)!=1 or delta[0][0]!=key:
            hidden += 1
        if delta == [(key,leaves(card)[key], value)]:
            corrected.append(i)
        _, http, rsp = replay(app,text,wire(result))
        passed += int(http==200 and rsp.get("person")==bind(result,app.data))
    stopped,latency = [],[]
    for i,(kind,text) in enumerate(UNCLEAR):
        t = perf_counter_ns()
        try:
            plan(text) if kind=="create" else revise(card,text,(),f)
        except ValueError:
            stopped.append(i)
        latency.append((perf_counter_ns()-t)//1000)
        assert card==base
    return dict(exact=corrected, hidden=hidden, complete_after_edit=passed, stops=stopped,
                edit_us=summary(times), stop_us=summary(latency))


def evaluate(exe,directory):
    raw = rows(directory/"run05.jsonl")
    strong = rows(directory/"run3.jsonl")
    choices = rows(directory/"selector.jsonl")
    a,b,c,swap = [[x for x in group if x["arm"]==name]
                  for group,name in ((raw,"A"),(raw,"B"),(choices,"C"),(choices,"swap"))]
    for group,size in ((a,4),(b,20),(strong,20),(c,20),(swap,20)):
        assert [r["index"] for r in group] == list(range(size)), "Неполный или дублированный корпус"
    with studio(exe) as app:
        terms = {"A05":scores(app,a), "B05":scores(app,b), "B3":scores(app,strong),
                 "C05":scores(app,c), "edits":changes(app)}
    terms["C05"].pop("token_out")
    terms["C05"]["letters"]=dict(Counter(x.get("text") for r in c for x in r["calls"]))
    for group in swap:
        check_record(group)
    for k in ("memory","choice"):
        terms["C05"][k] = dict(Counter(r["picks"].get(k) for r in c))
        terms["C05"]["changed_"+k] = sum(x["picks"].get(k)!=y["picks"].get(k) for x,y in zip(c,swap))
    terms["C05"]["distinct_pairs"]=len({tuple(sorted(x["picks"].items())) for x in c})
    terms["C05"]["same_pair_after_swap"]=sum(x["picks"]==y["picks"] for x,y in zip(c,swap))
    return terms


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Уберите ключ -O")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    p.add_argument("--directory",default=HERE/"evidence",type=Path)
    args=p.parse_args()
    print(json.dumps(evaluate(args.exe,args.directory),ensure_ascii=False,indent=2))
