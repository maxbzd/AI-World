"""Secondary diagnostic, NOT a new provider route in the game.

Same writer prompt and inputs; compare JSON mode vs grammar at the local
decoder. The forced shape knows the R6 field types, never reference answers.
"""
from argparse import ArgumentParser
from copy import deepcopy
import json
from pathlib import Path
from experiment import digest,dump,request,response,run,send,source,studio
from replay import assess,lines,summarize

CASES = [
    ("Инесса Шесть",39,"Профессия: инженер; оклад: 13800 грн. Остаётся в найме, хочет переставить столы в цехе и вечерами играть в настольный теннис.",
     "engineer",13800,"теннис",None),
    ("Стас Кукушкин",55,"Профессия: настройщик музейных часов; график: смены; оклад: 15400 грн. Раньше шил обувь. Мечтает привезти маму на край моря.",
     "настройщик музейных часов",15400,"мор","shifts"),
    ("Яна Луна",27,"Профессия: нет. Ухаживает за бабушкой, дома рисует снежинки, не хочет превращать это в работу.",
     None,0,"снежин",None),
    ("Григорий Холод",48,"Профессия: учитель; оклад: 9300 грн. Учит английскому, забывает мелочи, ремонтирует с соседом старую лодку.",
     "teacher",9300,"лод",None),
]

def case(index):
    name,age,body,profession,wage,stem,schedule=CASES[index]
    text=f"{name}, {age}. Город: Киев; район: podilskyi; наличные: 3040 грн. {body}"
    target={"name":name,"age":age,"city":"kyiv","district":"podilskyi","cash":3040,
            "profession":profession,"wage":wage}
    if schedule is not None:
        target["occupation.schedule"]=schedule
    return dict(message=text,scope=None,expected=target,stem=stem)

def obj(props):
    return dict(type="object",properties=props,required=list(props),additionalProperties=False)

def schema(ctx):
    def walk(x,field=""):
        if field=="languages":
            return obj({"ru":{"enum":[.1,.2,.3,.4,.5,.6,.7,.8,.9,1]}})
        if field=="traits":
            return obj({k:{"enum":[0,.1,.2,.3,.4,.5,.6,.7,.8,.9,1]} for k in x})
        if isinstance(x,dict):
            return obj({k:walk(v,k) for k,v in x.items()})
        if isinstance(x,list):
            return dict(type="array",items={"type":"string","minLength":2},minItems=1,maxItems=3)
        if field=="citizenship":
            return {"type":"string","pattern":"^[A-Z]{2}$"}
        if field=="field":
            return {"enum":ctx["fields"]}
        if field in {"lifestyle","sex","schedule"}:
            return {"enum":x.split("|")}
        if isinstance(x,bool):
            return {"type":"boolean"}
        if isinstance(x,int):
            if field=="height_cm":
                return dict(type="integer",minimum=40,maximum=272)
            return dict(type="integer",minimum=0,maximum=100)
        minimum={"biography":120,"essence":40,"style":18,"childhood":18,"headline":15,
                 "summary":18,"home":18}.get(field,2)
        return dict(type="string", minLength=minimum)
    assert set(ctx["fixed"]) >= {"age","name","city","district","cash","profession"}
    assert not ({"wage","cash","profession","city","district"} & set(ctx["sample"]))
    return obj({"reply":{"type":"string","minLength":2},
                "person":{"anyOf":[walk(ctx["sample"]),{"type":"null"}]}})

def batch(app):
    jobs=[]
    for i in range(len(CASES)):
        path,params=request(app,case(i),"C")
        status,_=send(app,path,params,lambda _:response({"reply":"Уточните","person":None}))
        assert status==200 and len(app.model.sent)==1
        raw=app.model.sent[0]
        ctx=json.loads(raw["messages"][1]["content"])
        raw.update(model="studio-q3",seed=370800+i,max_tokens=1800)
        guided=deepcopy(raw)
        guided["response_format"]={"type":"json_schema","json_schema":{
            "name":"character","strict":True,"schema":schema(ctx)}}
        assert {k for k in raw if raw[k]!=guided[k]}=={"response_format"}
        for arm in ("CG" if i%2==0 else "GC"):
            jobs.append((f"Q{i+1:02}",arm,raw if arm=="C" else guided))
    return jobs

def main(exe,directory,collect,export=None):
    file=directory/"guided.jsonl"
    output=directory/"guided.replay"
    with studio(exe) as app:
        jobs=batch(app)
    if collect:
        with file.open("x",encoding="utf8") as f:
            for job in jobs:
                r=run(job,port=37418)
                print(dump(r),file=f,flush=True)
                print(r["id"],r["arm"],r.get("finish",r.get("error")),r.get("tokens"),r.get("ms"),flush=True)
    scores=[]
    rows=lines(file)
    with studio(exe) as app:
        for (key,arm,body),row in zip(jobs,rows,strict=True):
            assert (row["id"],row["arm"],row["input_hash"])==(key,arm,digest(body))
            item=case(int(key[1:])-1)
            if "error" in row:
                scores.append(dict(id=key,arm=arm,route="model",calls=1,outcome=row["error"]))
                continue
            status,response_body=send(app,*request(app,item,"C"),lambda _:row)
            assert len(app.model.sent)==1
            result=assess(item,source(app),status,response_body)
            score=dict(id=key,arm=arm,calls=1,route="model",outcome=result,status=status)
            if "error" in response_body:
                score["reason"]=response_body["error"].split("Черновик не изменён. ")[-1][:180]
            if response_body.get("person"):
                score["card_hash"]=digest(response_body["person"])
                score["check_fields"]=[c["path"] for c in response_body.get("attention",[])]
            scores.append(score)
    if collect or export:
        output=export or output
        output.write_text("".join(dump(row)+"\n" for row in scores),encoding="utf8")
    else:
        assert lines(output)==scores
    for arm in ("C","G"):
        print("guided",arm,summarize([r for r in rows if r["arm"]==arm],[r for r in scores if r["arm"]==arm]))

if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("exe",type=Path)
    p.add_argument("directory",type=Path)
    p.add_argument("--collect",action="store_true")
    p.add_argument("--score-to",type=Path,help="Recalculate against another revision without performing inference")
    a=p.parse_args()
    main(a.exe,a.directory,a.collect,a.score_to)
