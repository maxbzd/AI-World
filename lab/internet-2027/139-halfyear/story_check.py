"""Reconcile anonymous journal references in a completed assigned scenario.
This verifies the LOGGED facts, not autonomous choice, competency or native provenance by itself.
"""
import argparse
import copy
import json
import sys
from pathlib import Path
from halfyear import Invalid, require, LEISURE, SPEND

STEPS=("learn_v1:publish learn_v1:submit learn_v1:submit vacancy132:resume vacancy132:post vacancy132:apply vacancy132:interview vacancy132:offer vacancy132:sign creative_v1:draw creative_v1:make creative_v1:publish creative_v1:invite creative_v1:answer freelance_v1:open freelance_v1:offer freelance_v1:select freelance_v1:outline freelance_v1:approve freelance_v1:submit freelance_v1:accept").split()

def audit(s,primary,expect_declined=False):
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
    require(primary["schema"]==1 and primary["header"]==s["header"] and primary["clock"]==s["final_clock"],"primary world mismatch")
    def digest(v):
        return isinstance(v,str) and len(v)==64 and all(c in "0123456789abcdef" for c in v)
    require(digest(primary["journal"]) and primary["events"]>=ids[-1],"invalid primary journal")
    src=primary["source"];obs=primary["native_reads"]
    for name,i in (("sign",8),("invite",12),("answer",13),("open",14),("select",16),("settlement",20)):
        f=src[name]
        require(digest(f["raw_sha256"]) and (f["seq"],f["minute"],f["actor"])==(ids[i],t[i],q[i]["actor"]),"source mismatch: "+name)
    sign=src["sign"];hire=q[8]["hire"]
    require(s["hire_observed"] is True and hire=={k:sign[k] for k in ("candidate","company","previous","wage_minor")}
            and sign["candidate"]==a and sign["company"]==s["market"] and sign["application"]==ids[5]
            and sign["previous"] is None and sign["wage_minor"]>0,"signed native hire mismatch")
    require(obs["staff"]==dict(before=dict(resident=a,company=sign["company"],employer=None,staff_wage=None),
            after=dict(resident=a,company=sign["company"],employer=sign["company"],staff_wage=sign["wage_minor"])),"staff before/after not observed")
    w=src["payroll"]
    require(digest(w["raw_sha256"]) and w["firm"]==sign["company"] and w["actor"]==a
            and w["seq"]>ids[-1] and t[-1]<=w["minute"]<=primary["clock"] and w["amount_minor"]>0
            and s["pupil_payroll"]==[w[k] for k in ("seq","minute","actor","amount_minor")],"source payroll mismatch")
    require(set(src["ordinary"])==set(s["returned_to_leisure"])=={str(a),str(b)},"unexpected leisure participant")
    for who in (a,b):
        v=src["ordinary"][str(who)]
        require(digest(v["raw_sha256"]) and type(v["index"]) is int and v["index"]>=0 and v["actor"]==who
                and v["seq"]>ids[-1] and t[-1]<=v["minute"]<=primary["clock"] and v["minutes"]>0
                and ((v["kind"]=="leisure" and v["activity"] in LEISURE) or (v["kind"]=="spend_time" and v["activity"] in SPEND))
                and s["returned_to_leisure"][str(who)]==[v[k] for k in ("seq","minute","activity","minutes")],"source voluntary activity mismatch")
    inv,ans,opened,sel,payment=(src[k] for k in ("invite","answer","open","select","settlement"))
    accepted=not expect_declined
    require(inv["target"]==b and inv["board"]==ids[10] and ans["invitation"]==inv["seq"]
            and ans["accept"] is accepted and q[13]["accepted_invitation"] is accepted,"native invitation decision contradicts requested scenario")
    require(obs["letter"]=={"id":inv["seq"],"from":o,"to":b,"board":s["board"],"status":"interested" if accepted else "declined"},"native letter readback mismatch")
    key=opened["request_id"]
    require(q[14]["request_key"]==key and opened["service"]==fee and sel["order"]==payment["order"]==opened["seq"]==s["order"]
            and sel["worker"]==b and payment["transfer"]==q[-1]["transfer"],"actual open, worker or payment differs")
    if accepted:
        causal=f"h139-{s['seed']}-inv-{inv['seq']}-ans-{ans['seq']}-from-{inv['actor']}-to-{inv['target']}"
        require(key==causal and s["scenario"]=="accepted_owner_link" and s["invitation_link"]==dict(kind="owner_test_correlation_not_game_automation",key=causal),"paid order lacks assigned invitation correlation")
    else:
        require(key==f"independent-{s['seed']}-{opened['minute']}" and s["scenario"]=="declined_then_independent_order"
                and s["invitation_link"] is None,"decline was misreported as linked work")
    rt=obs["retry"];paid=payment["seq"]
    require(src["settlement_request_seqs"]==[paid] and rt["request_id"]==payment["request_id"] and rt["before_seq"]==rt["after_seq"]==paid
            and rt["reply"]==dict(accepted=True,cost_minutes=0,event_refs=[paid],reason="already_recorded",revision=paid,transfer=None)
            and s["repeat"]==dict(seq=paid,reason=rt["reply"]["reason"],cost_minutes=0,transfer=None,new_rows=0),"repeat of same actual request did not reconcile")
    return dict(seed=s["seed"],journal_steps=len(q),gate="passed",scope="assigned native scenario, not autonomous",
                assigned_invitation_correlated=accepted,declined_independent_paid=not accepted,autonomous_conversion_proven=False)

def challenge(s,primary):
    changes=[
        ("actor",lambda x:x["chain"][5].update(actor=x["artist"])),
        ("same-sized wrong order",lambda x:x["chain"][19]["links"].update(for_order=x["order"]+1)),
        ("wrong employer",lambda x:x["chain"][8]["hire"].update(company=x["market"]+1)),
        ("early accepted offer",lambda x:x["chain"][7].update(minute=x["chain"][6]["minute"])),
        ("phantom settlement",lambda x:x["balances_after"].__setitem__(2,x["balances_after"][2]+1)),
        ("duplicate chain",lambda x:x["chain"][4].update(seq=x["chain"][3]["seq"])),
        ("fake course completion",lambda x:x["chain"][2].update(completed_at=None)),
        ("wrong portfolio",lambda x:x["chain"][12]["links"].update(board=x["board"]+2))]
    changes.extend([
        ("paid shift as leisure",lambda x:x["returned_to_leisure"][str(x["artist"])].__setitem__(2,"paid_shift")),
        ("fabricated leisure minutes",lambda x:x["returned_to_leisure"][str(x["learner"])].__setitem__(3,1)),
        ("hire not observed",lambda x:x.update(hire_observed=False)),
        ("invented payroll amount",lambda x:x["pupil_payroll"].__setitem__(3,1)),
        ("invented contract",lambda x:x["chain"][8]["hire"].update(wage_minor=2)),
        ("declined invitation",lambda x:x["chain"][13].update(accepted_invitation=False)),
        ("unrelated paid order",lambda x:x["chain"][14].update(request_key="unrelated")),
        ("missing owner correlation",lambda x:x.update(invitation_link=None)),
        ("wrong repeat event",lambda x:x["repeat"].update(seq=x["payment_seq"]+1)),
        ("duplicate settlement",lambda x:x["repeat"].update(new_rows=1)),
        ("repeat charged",lambda x:x["repeat"].update(transfer=x["chain"][-1]["transfer"])),
        ("repeat has time cost",lambda x:x["repeat"].update(cost_minutes=1))])
    rejected=[]
    for name,change in changes:
        altered=copy.deepcopy(s);change(altered)
        try:audit(altered,primary)
        except Invalid as e:rejected.append([name,str(e)])
        else:raise Invalid("mutation escaped: "+name)
    return rejected

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("trace",type=Path);p.add_argument("--mutations",action="store_true")
    p.add_argument("--primary",type=Path);p.add_argument("--expect-declined",action="store_true")
    a=p.parse_args()
    try:
        s=json.loads(a.trace.read_text());e=json.loads((a.primary or a.trace.parent/f"primary-{s['seed']}.json").read_text());r=audit(s,e,a.expect_declined)
        if a.mutations:
            require(not a.expect_declined,"mutations require a positive control");r["detected"]=challenge(s,e)
        print(json.dumps(r,ensure_ascii=False))
    except (Invalid,ValueError,TypeError,KeyError,OSError,IndexError) as e:
        print("BLOCKED:",e,file=sys.stderr);sys.exit(2)
