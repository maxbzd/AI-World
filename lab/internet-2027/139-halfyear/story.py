"""Assigned, strictly local owner scenario. One generated market; two different residents.
Prints bounded, anonymous journal evidence (never raw world files, names or input text).
"""
import argparse
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from halfyear import Invalid, require, LEISURE, SPEND
from primary139 import read_primary

def play(repo, bindir, seed, trace, evidence_dir=None, decline=False):
    observed={}
    nb=0
    env={k:v for k,v in os.environ.items() if not k.startswith("AIWORLD_")}
    env.update(AIWORLD_LEARN="1",AIWORLD_FREELANCE="1")
    with tempfile.TemporaryDirectory(prefix="worker139-") as td:
        db=Path(td)/"synthetic.db"; scope=f"worker139-{seed}"
        def call(bin,*args,body=None,allow=(0,),expected_error=None):
            nonlocal nb
            nb+=1
            p=subprocess.run([str(bindir/bin),*map(str,args)],cwd=repo,env=env,
                input=None if body is None else json.dumps(body,ensure_ascii=False),
                text=True,capture_output=True,timeout=60)
            if expected_error is not None:
                require(p.returncode!=0 and expected_error in p.stderr,"wrong negative-control diagnostic")
                return None
            if p.returncode not in allow:
                why=(p.stderr or p.stdout).strip().splitlines()[0][:200] if p.stderr or p.stdout else "no details"
                raise Invalid(f"{bin}: exit {p.returncode}: {why}")
            return json.loads(p.stdout)
        def sql(q,params=()):
            with contextlib.closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)) as c:
                c.execute("pragma query_only=on")
                return c.execute(q,params).fetchall()
        def trace_event(seq,kind,who,action):
            rows=sql("select t,kind,payload from events where seq=?", (seq,))
            require(len(rows)==1 and rows[0][1]==kind,"receipt has wrong seq/kind")
            t,k,raw=rows[0]; e=json.loads(raw)["record"]
            q=e[{"learn_v1":"request","vacancy132":"req","creative_v1":"request","freelance_v1":"command"}[k]]
            op=q.get("action",q.get("op")); verb=op.get("kind",op.get("op",op.get("type")))
            require(q["actor"]==who and verb==action,"receipt has wrong actor/action")
            row=dict(seq=seq,minute=t,kind=k,actor=who,action=action)
            # Keep numeric referents and charged effects only, never CV, course answer,
            # image title, message, file scope, username or raw payload.
            row["links"]={key:op[key] for key in ("application","vacancy","order","for_order","worker",
                "board","recipient","invitation","course","module") if key in op}
            if k=="learn_v1":
                rc=e["receipt"]
                row["receipt"]={key:rc[key] for key in ("seq","course","passed","amount_minor","cost_minutes")}
                row["completed_at"]=(rc.get("progress") or {}).get("completed_at")
            if k=="vacancy132" and e.get("hire"):
                row["hire"]={key:e["hire"][key] for key in ("candidate","company","previous","wage_minor")}
            if k=="creative_v1" and action=="answer":row["accepted_invitation"]=op["accept"]
            if k=="freelance_v1" and action=="open":row["request_key"]=q["request_id"]
            if k=="creative_v1" and op.get("source",{}).get("kind")=="tile":
                row["links"]["tile"]=op["source"]["id"]
            if k=="freelance_v1" and e.get("transfer"):
                row["transfer"]={key:e["transfer"][key] for key in ("buyer","worker","service","gross_minor","fee_minor")}
            trace["chain"].append(row)
            return seq
        def snap():return call("examples/vacancy132_world","snapshot",db)
        def now():return int(sql("select value from meta where key='now'")[0][0])
        def until(t):
            if t>now():call("examples/vacancy132_world","advance",db,t-now())
        def weekday_slot(minute):
            t=now();return t//1440*1440+minute+(1440 if t%1440>minute else 0)
        def vac(obj):return call("aiworld","vacancies","--db",db,body=obj)
        def vact(w,op,reject=None,**kw):
            s=vac({"type":"status"})
            q=dict(scope=s["scope"],revision=s["revision"],actor=w,id=f"v-{s['revision']}-{w}",op=dict(type=op,**kw))
            cmd={"type":"act","request":q}
            if reject:
                before=snap()
                call("aiworld","vacancies","--db",db,body=cmd,expected_error=reject)
                require(vac({"type":"status"})["revision"]==s["revision"] and snap()==before,"early offer mutated market")
                trace["refusals"].append(dict(module=132,at=now(),actor=w,reason=reject,revision=s["revision"],mutated=False))
                return None
            r=vac(cmd);return trace_event(r["event"],"vacancy132",w,op)
        def learn(w,*args,allow=(0,)):
            return call("aiworld-learn","--db",db,"--actor",w,*args,allow=allow)
        def lesson(w,kind,**kw):
            for attempt in range(5):
                d=learn(w)
                q=dict(world_id=d["world_id"],request_id=f"l-{d['revision']}-{w}",actor=w,
                    expected_revision=d["revision"],expected_minute=d["now_minute"],action=dict(kind=kind,**kw))
                r=learn(w,"--god-json",json.dumps(q,ensure_ascii=False),allow=(0,2))
                if r["accepted"]:
                    trace_event(r["event_refs"][0],"learn_v1",w,kind);return r
                trace["refusals"].append(dict(module=134,at=now(),actor=w,reason=r["reason"]))
                require(r["reason"] in ("Busy","Meeting","Shift"),"unexpected lesson refusal: "+r["reason"])
                until(now()+1440)
            raise Invalid("no lesson window in five attempts")
        def cre(w,kind,**kw):
            args=(db,scope,w)
            v=call("examples/creative139",*args,"view")
            q=dict(world_id=scope,actor=w,expected_revision=v["revision"],expected_minute=v["minute"],
                   request_id=f"art-{v['revision']}",action=dict(kind=kind,**kw))
            r=call("examples/creative139",*args,"act",body=q)
            require(r["accepted"],"creative refusal: "+r["reason"])
            return trace_event(r["event_refs"][0],"creative_v1",w,kind)
        def view(w):return call("aiworld-freelance","--db",db,"--actor",w)
        def job(w,op,cause_key=None,**kw):
            d=view(w);args=("--db",db,"--actor",w,"--god")
            q=dict(actor=w,world_id=d["world_id"],request_id=cause_key or f"f-{d['revision']}-{w}",
                   expected_minute=d["now_minute"],expected_revision=d["revision"],
                   expected_state=d["state"],action=dict(op=op,**kw))
            r=call("aiworld-freelance",*args,body=q)
            require(r["accepted"] and r["reason"]=="recorded","no freelance acceptance")
            seq=trace_event(r["event_refs"][0],"freelance_v1",w,op)
            if op=="accept":
                before_tip=sql("select max(seq) from events")[0][0]
                repeat=call("aiworld-freelance",*args,body=q)
                after_tip=sql("select max(seq) from events")[0][0]
                observed["retry"]={"request_id":q["request_id"],"before_seq":before_tip,"after_seq":after_tip,"reply":repeat}
                trace["repeat"]={"seq":repeat["event_refs"][0],"reason":repeat["reason"],"cost_minutes":repeat["cost_minutes"],"transfer":repeat["transfer"],"new_rows":after_tip-before_tip}
                require(repeat["event_refs"]==[seq] and repeat["transfer"] is None and
                        repeat["cost_minutes"]==0 and repeat["reason"]=="already_recorded","repeat moved funds")
            return seq
        setup=call("examples/vacancy132_world","setup",db,seed)
        ids=setup["ids"];owners=ids[:3];owner=owners[0]
        company=next(x for x in setup["companies"] if x["owner"]==owner)
        eligible=[r["id"] for r in snap()["residents"] if r["id"] not in owners and r["employer"] is None]
        require(len(eligible)>=2,"too few independent residents")
        pupil=eligible[0]
        born=json.loads(sql("select payload from events where seq=1 and kind='world_created'")[0][0])
        require(born["seed"]==seed and born["residents"]==24,"incorrect market origin")
        trace.update(seed=seed,learner=pupil,employer=owner,market=company["id"],owner_assigned=True,
                     header={k:born[k] for k in ("seed","residents","pack","pack_hash","start")})
        until(450)
        course=lesson(owner,"publish",brief=dict(title="Учебная мастерская",places=48,taken=19,ticket_minor=3840,fee_minor=345))["receipt"]["course"]
        first=lesson(pupil,"submit",course=course,module=1,copy="Свободно: 29",quoted_minor=345)
        require(first["receipt"]["passed"] and first["amount_minor"]==345,"no first credit")
        until(now()+1440)
        second=lesson(pupil,"submit",course=course,module=2,copy="За двоих: 76,80 грн",quoted_minor=0)
        require(second["receipt"]["passed"] and second["receipt"]["progress"]["completed_at"],"unfinished course")
        until(now()+45)
        vac({"type":"enable"})
        vact(pupil,"resume",summary="Практика учебной мастерской",automatic=False)
        posting=vact(owner,"post",terms=dict(company=company["id"],site="linked_in",title="Работа в мастерской",
                         duties="Проверять результаты вымышленных учебных проектов",city=company["city"],wage_minor=3500000,mode="remote"))
        app=vact(pupil,"apply",vacancy=posting)
        vact(owner,"interview",application=app)
        vact(owner,"offer",application=app,reject="сначала завершите 45-минутное собеседование")
        until(now()+45);vact(owner,"offer",application=app)
        before=snap()
        require(next(x["employer"] for x in before["residents"] if x["id"]==pupil) is None,"offer is not hire")
        vact(pupil,"sign",application=app)
        after_hire=snap()
        def staffing(snapshot):
            resident=next(x for x in snapshot["residents"] if x["id"]==pupil)
            firm=next(x for x in snapshot["companies"] if x["id"]==company["id"])
            return {"resident":resident["id"],"employer":resident["employer"],"company":firm["id"],"staff_wage":firm["staff"].get(str(pupil))}
        observed["staff"]={"before":staffing(before),"after":staffing(after_hire)}
        staff=next(x for x in after_hire["companies"] if x["id"]==company["id"])["staff"]
        require(staff[str(pupil)]==3500000,"no core staff change")
        trace["hire_observed"]=True
        until(weekday_slot(1200))
        available=[]
        for rid in eligible[1:]:
            x=view(rid)
            if x["free_now"] and x["free_for_submission"]:
                available.append(rid);break
        require(available,"no second worker available")
        artist=available[0];trace["artist"]=artist;service=owners[2]
        tile=cre(artist,"draw",title="Вечерний рисунок",pixels="30"+"0"*34)
        board=cre(artist,"make",title="Личная работа",role="illustrator",contact=True,layout="lead",
                  source={"kind":"tile","id":tile},partner=None)
        cre(artist,"publish",board=board)
        buyer_cases=call("examples/creative139",db,scope,owner,"view")["cases"]
        require(any(x["id"]==board and x["owner"]==artist for x in buyer_cases),"buyer cannot see portfolio")
        invite=cre(owner,"invite",board=board,recipient=artist)
        answer=cre(artist,"answer",invitation=invite,accept=not decline)
        letters=call("examples/creative139",db,scope,owner,"view")["letters"]
        letter=next(l for l in letters if l["id"]==invite)
        observed["letter"]={k:letter[k] for k in ("id","from","to","board","status")}
        require(letter["from"]==owner and letter["to"]==artist and letter["board"]==board,"mismatched letter")
        if decline:
            require(letter["status"]=="declined","declined answer not retained")
            cause=f"independent-{seed}-{now()}";trace["invitation_link"]=None
        else:
            require(letter["status"]=="interested","accepted answer not retained")
            cause=f"h139-{seed}-inv-{invite}-ans-{answer}-from-{owner}-to-{artist}"
            trace["invitation_link"]={"kind":"owner_test_correlation_not_game_automation","key":cause}
        trace["scenario"]="declined_then_independent_order" if decline else "accepted_owner_link"
        terms=dict(brief=dict(reserve_uah=1000,split="double_first",min_skill=0),price_minor=12345,days=10,service=service)
        order=job(owner,"open",cause_key=cause,terms=terms);job(artist,"offer",order=order,price_minor=12345)
        job(owner,"select",order=order,worker=artist);job(artist,"outline",order=order,weights=[2,1,1,1])
        until(now()+30);job(owner,"approve",order=order,advance=False)
        for _ in range(7):
            until(weekday_slot(1200) if now()%1440!=1200 else now()+1440)
            if view(artist)["free_for_submission"]:break
        else:raise Invalid("no delivery window before deadline")
        job(artist,"submit",order=order,for_order=order,weekly_uah=[400,200,200,200])
        until(now()+45)
        parties=[owner,artist,service];bals=lambda:[view(i)["cash_minor"] for i in parties]
        before=bals();paid=job(owner,"accept",order=order);after=bals()
        delta=[a-b for a,b in zip(after,before)];require(delta==[-12345,12000,345],"incorrect native payment")
        trace.update(settlement_delta=delta,balances_before=before,balances_after=after,order=order,board=board,payment_seq=paid,service=service)
        until(now()+32*1440)
        # Find an actual post-hire company payment and optional time after the order, not suggestions.
        for seq,t,k,who,raw in sql("select seq,t,kind,subject,payload from events where seq>? order by seq",(paid,)):
            ev=json.loads(raw)
            if k=="business_monthly" and ev["id"]==company["id"]:
                for person,amount in ev["wages"]:
                    if person==pupil and amount>0:trace.setdefault("pupil_payroll",[seq,t,person,amount])
            if k=="action_resolved" and who in (artist,pupil):
                for a in ev["actions"]:
                    p=a["primitive"]
                    if a["ok"] and a["minutes"]>0 and ((p["kind"]=="leisure" and p.get("activity") in LEISURE) or
                        (p["kind"]=="spend_time" and p.get("activity") in SPEND)):
                        trace.setdefault("returned_to_leisure",{}).setdefault(str(who),[seq,t,p["activity"],a["minutes"]])
        require("pupil_payroll" in trace,"no pay from signed employer within 32 days")
        require(set(trace.get("returned_to_leisure",{}))=={str(artist),str(pupil)},"missing post-work optional time")
        require(bool(learn(pupil)["cards"]) and any(x["id"]==board for x in call("examples/creative139",db,scope,owner,"view")["cases"]),
                "reopened shared world lost course or portfolio")
        trace.update(checks="passed",calls=nb,final_clock=now())
        if evidence_dir is not None:
            evidence_dir.mkdir(parents=True,exist_ok=True)
            primary=read_primary(db,observed)
            (evidence_dir/f"primary-{seed}.json").write_text(json.dumps(primary,ensure_ascii=False,indent=2)+"\n")
    return trace

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("repo",type=Path);p.add_argument("bindir",type=Path);p.add_argument("seed",type=int)
    p.add_argument("--primary-dir",type=Path,help="export independent sanitized native witnesses")
    p.add_argument("--decline-and-independent",action="store_true",help="negative scenario: decline, then stage an unrelated paid job")
    a=p.parse_args();trace={"chain":[],"refusals":[],"scope":"four pinned modules, shared test market; staged, not autonomous"}
    try:play(a.repo.resolve(),a.bindir.resolve(),a.seed,trace,a.primary_dir,a.decline_and_independent)
    except (Invalid,OSError,ValueError,KeyError,StopIteration,IndexError,subprocess.TimeoutExpired) as e:
        trace.update(checks="blocked",reason=str(e));print(json.dumps(trace,ensure_ascii=False));sys.exit(2)
    print(json.dumps(trace,ensure_ascii=False))

