"""Reconcile anonymous journal references in a completed assigned scenario.
This verifies the LOGGED facts, not autonomous choice, competency or native provenance by itself.
"""
import argparse
import copy
import json
import sys
from pathlib import Path
from halfyear import Invalid, require

STEPS=("learn_v1:publish learn_v1:submit learn_v1:submit vacancy132:resume vacancy132:post vacancy132:apply vacancy132:interview vacancy132:offer vacancy132:sign creative_v1:draw creative_v1:make creative_v1:publish creative_v1:invite creative_v1:answer freelance_v1:open freelance_v1:offer freelance_v1:select freelance_v1:outline freelance_v1:approve freelance_v1:submit freelance_v1:accept").split()

def audit(s):
    require(s["checks"]=="passed" and s["owner_assigned"] is True,"not a completed assigned route")
    a,b,o,fee=(s[k] for k in ("learner","artist","employer","service"))
    require(len({a,b,o,fee})==4 and s["header"]["seed"]==s["seed"] and s["header"]["residents"]==24 and s["header"]["pack"]=="kyiv-2019","wrong world or roles")
    q=s["chain"]
    require([x["kind"]+":"+x["action"] for x in q]==STEPS,"missing or reordered step")
    require([x["actor"] for x in q]==[o,a,a,a,o,a,o,o,a,b,b,b,o,b,o,b,o,b,o,b,o],"wrong actor")
    ids=[x["seq"] for x in q]
    require(all(type(i) is int for i in ids) and all(x<y for x,y in zip(ids,ids[1:])),"duplicate or unordered receipt")
    t=[x["minute"] for x in q];require(t==sorted(t) and t[-1]<s["final_clock"],"clock mismatch")
    course=q[0]["receipt"]["course"]
    for i,amount in [(1,345),(2,0)]:
        r=q[i];require(r["receipt"]["seq"]==ids[i] and r["links"]=={"course":course,"module":i}
                        and r["receipt"]["course"]==course and r["receipt"]["passed"] is True and
                        r["receipt"]["amount_minor"]==amount,"course credit mismatch")
    require(q[2]["completed_at"]==t[2],"course not completed")
    require(q[5]["links"]["vacancy"]==ids[4] and all(q[i]["links"]["application"]==ids[5] for i in (6,7,8)),"wrong vacancy/application")
    require(q[8]["hire"]==dict(candidate=a,company=s["market"],previous=None,wage_minor=3500000),"no native hire")
    r=[r for r in s["refusals"] if r["module"]==132]
    require(len(r)==1 and r[0]["mutated"] is False and r[0]["revision"]==ids[6] and
            r[0]["actor"]==o and r[0]["at"]==t[6] and t[7]>=t[6]+45,"offer timing/refusal mismatch")
    require(q[10]["links"]["tile"]==ids[9] and q[11]["links"]["board"]==s["board"]==ids[10] and
            q[12]["links"]=={"board":ids[10],"recipient":b} and q[13]["links"]["invitation"]==ids[12],"wrong portfolio/invitation")
    require(s["order"]==ids[14] and all(q[i]["links"]["order"]==s["order"] for i in range(15,21)) and
            q[16]["links"]["worker"]==b and q[19]["links"]["for_order"]==ids[14],"wrong order")
    require(s["payment_seq"]==ids[20] and q[20]["transfer"]==dict(buyer=o,worker=b,service=fee,gross_minor=12345,fee_minor=345),"invalid transfer")
    delta=[y-x for x,y in zip(s["balances_before"],s["balances_after"],strict=True)]
    require(delta==s["settlement_delta"]==[-12345,12000,345],"balances do not reconcile")
    p=s["pupil_payroll"];require(p[0]>ids[8] and t[8]<=p[1]<=s["final_clock"] and p[2]==a and p[3]>0,"missing later payroll")
    for who in [a,b]:
        v=s["returned_to_leisure"][str(who)]
        require(v[0]>ids[-1] and t[-1]<=v[1]<=s["final_clock"] and v[3]>0,"missing later voluntary minutes")
    return dict(seed=s["seed"],journal_steps=len(q),scope="assigned native scenario, not autonomous",gate="passed")

def challenge(s):
    changes=[
        ("actor",lambda x:x["chain"][5].update(actor=x["artist"])),
        ("same-sized wrong order",lambda x:x["chain"][19]["links"].update(for_order=x["order"]+1)),
        ("wrong employer",lambda x:x["chain"][8]["hire"].update(company=x["market"]+1)),
        ("early accepted offer",lambda x:x["chain"][7].update(minute=x["chain"][6]["minute"])),
        ("phantom settlement",lambda x:x["balances_after"].__setitem__(2,x["balances_after"][2]+1)),
        ("duplicate chain",lambda x:x["chain"][4].update(seq=x["chain"][3]["seq"])),
        ("fake course completion",lambda x:x["chain"][2].update(completed_at=None)),
        ("wrong portfolio",lambda x:x["chain"][12]["links"].update(board=x["board"]+2))]
    rejected=[]
    for name,change in changes:
        altered=copy.deepcopy(s);change(altered)
        try:audit(altered)
        except Invalid as e:rejected.append([name,str(e)])
        else:raise Invalid("mutation escaped: "+name)
    return rejected

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("trace",type=Path);p.add_argument("--mutations",action="store_true")
    a=p.parse_args()
    try:
        s=json.loads(a.trace.read_text());r=audit(s)
        if a.mutations:r["detected"]=challenge(s)
        print(json.dumps(r,ensure_ascii=False))
    except (Invalid,ValueError,TypeError,KeyError,OSError,IndexError) as e:
        print("BLOCKED:",e,file=sys.stderr);sys.exit(2)
