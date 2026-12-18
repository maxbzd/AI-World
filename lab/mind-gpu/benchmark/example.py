"""Create public invented demonstration inputs, never a final set or real AI output."""
import argparse
from pathlib import Path
import bench as b

def spec():
    case={"id":"demo-ru","root":"invented-scene-1","language":"ru","observation":"Хочу репетировать без зрителей. Как начать?",
          "allowed_tools":[],"measures":["language","intent","unwanted_business","action","effect"]}
    uk=dict(case,id="demo-uk",language="uk",observation="Хочу репетирувати без глядачів. Як почати?")
    arms={"rules":b.rules_spec()}
    for k,m in [("own","local"),("gpt","openai.responses"),("claude","anthropic.messages"),
                ("gemini","google.generateContent"),("other","other.offline")]:
        arms[k]={"mode":m,"model":"fixture-"+k,"revision":b.h(["fixture-artifact",k]),
                 "template_sha256":b.h(["fixture-template",m]),"decoder":"fixture-native-no-tools"}
    return {"run":"demo-1","stage":"fixture","engine_sha":None,"data_owner":"demo-keeper","train_owner":"demo-trainer",
            "judges":["demo-r1","demo-r2","demo-tie"],"source_commitment":b.h("invented-public-smoke"),
            "arms":arms,"cases":[case,uk]}

def attempt(s,c,a,status,text,kind="primary"):
    return {"case":c["id"],"arm":a,"run":s["run"],"registration_sha256":b.registration_sha256(s),"visible_sha256":b.h(b.view(c)),"arm_sha256":b.h(s["arms"][a]),
            "kind":kind,"status":status,"text":text}
def data():
    s=spec();rows=[]
    for c in s["cases"]:
        rows.append(attempt(s,c,"rules",b.SUCCESS,b.controls(b.raw(b.view(c)))))
        for a in ("gpt","claude","gemini","other"): rows.append(attempt(s,c,a,"not_sent",None))
        rows.append(attempt(s,c,"own","error",None))
        rows.append(attempt(s,c,"own",b.SUCCESS,"Демонстрационный запасной текст.","fallback"))
    return s,rows

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("new_directory");d=Path(p.parse_args().new_directory);d.mkdir(exist_ok=False)
    s,rows=data()
    for name,obj in [("spec",s),("attempts",rows),("evaluations",[])]:
        x=b.raw(obj)+b"\n";(d/(name+".json")).write_bytes(x);print(name,b.digest(x))
