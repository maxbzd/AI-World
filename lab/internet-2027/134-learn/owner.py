"""Replay the actual local-owner CLI with generated persons; no fixture writes."""
import argparse, json, os, pathlib, sqlite3, subprocess, tempfile

def exercise(bindir,seed,db):
    def invoke(who,*args,off=False,expect=0):
        env={**os.environ,"AIWORLD_LEARN":"0" if off else "1","AIWORLD_SOCIAL":"OFF"}
        cmd=[bindir/"aiworld-learn","--db",db,"--actor",str(who),*args]
        r=subprocess.run(cmd,capture_output=True,text=True,env=env)
        assert r.returncode in ([expect] if type(expect)==int else expect),(r.returncode,r.stderr,r.stdout)
        return json.loads(r.stdout) if r.stdout.strip() else None
    def request(who,key,kind,**data):
        d=invoke(who)
        return dict(world_id=d["world_id"],request_id=key,actor=who,expected_revision=d["revision"],
                    expected_minute=d["now_minute"],action={"kind":kind,**data})
    def submit(q,expected=0):
        return invoke(q["actor"],"--god-json",json.dumps(q,ensure_ascii=False),expect=expected)
    def advance(who,minute):
        key=invoke(who)["world_id"]
        return invoke(who,"--run-to",str(minute),"--world-id",key)
    subprocess.run([bindir/"aiworld","new","--db",db,"--residents","24","--seed",str(seed)],check=True,capture_output=True)
    available=[i for i in range(1,25) if invoke(i,expect=(0,1))]
    teacher,pupil=available[:2]
    assert invoke(pupil,off=True,expect=1) is None
    advance(teacher,450)
    issued=submit(request(teacher,"publish","publish",brief=dict(title="Стенд мастерской",places=48,taken=19,ticket_minor=3840,fee_minor=345)))
    course=issued["receipt"]["course"]
    assert issued["cost_minutes"]==30
    heading=invoke(pupil,"--titles")
    assert set(heading)=={"simulation","titles"} and len(heading["titles"])==3
    assert "Свободно:" not in json.dumps(heading,ensure_ascii=False)
    options=invoke(pupil)["cards"]
    assert options[-1]["course"]["teacher"]==teacher and len(options)==3
    assert all(card["quoted_minor"]==0 for card in options[:2])
    def task(key,step,text,fee):
        return request(pupil,key,"submit",course=course,module=step,copy=text,quoted_minor=fee)
    bad_price=submit(task("credit",1,"Свободно: 29",344),2)
    assert bad_price["reason"]=="PriceChanged"
    wrong=submit(task("miss",1,"Свободно: 48",345))
    assert wrong["receipt"]["passed"] is False and wrong["amount_minor"]==0
    assert submit(task("again",1,"Свободно: 29",345),2)["reason"]=="Busy"
    def window(key,day,step,text,fee):
        results=[]
        for extra in range(4):
            now=450+(day+extra)*1440
            advance(pupil,now)
            q=task(key+str(extra),step,text,fee)
            r=submit(q,(0,2))
            if r["accepted"]:
                assert r["receipt"]["passed"]
                return q,r,results
            assert r["reason"] in ["Busy","Meeting"]
            results.append(r["reason"])
        raise AssertionError(results)
    paid,r,refused=window("first",2,1,"Свободно: 29",345)
    assert r["amount_minor"]==345
    paused=submit(request(pupil,"pause","pause",course=course))
    assert paused["receipt"]["progress"]["paused"]
    now=invoke(pupil)["now_minute"]
    advance(pupil,now+7*1440)
    assert submit(task("suspended",2,"За двоих: 76,80 грн",0),2)["reason"]=="WrongStep"
    assert not submit(request(pupil,"resume","resume",course=course))["receipt"]["progress"]["paused"]
    _,final,other=window("second",now//1440+7,2,"За двоих: 76,80 грн",0)
    replay=submit(paid)
    assert replay["receipt"]==r["receipt"] and replay["reason"]=="Replayed" and replay["amount_minor"]==0
    assert final["receipt"]["progress"]["completed_at"] and final["amount_minor"]==0
    assert submit(task("done",2,"За двоих: 76,80 грн",0),2)["reason"]=="WrongStep"
    before=invoke(pupil)["revision"]
    closed=submit(request(teacher,"close","close",course=course))
    assert closed["revision"]==before+1
    saved=invoke(pupil)["cards"][-1]
    assert not saved["open"] and saved["progress"]==final["receipt"]["progress"]
    assert str(course) not in invoke(pupil,"--titles")["titles"]
    c=sqlite3.connect(f"file:{db}?mode=ro",uri=True)
    rows=[(n,t,json.loads(body)["record"]) for n,t,body in c.execute("select seq,t,payload from events where kind='learn_v1' order by seq")]
    c.close()
    moves=[(who,delta["amount"]) for n,t,r in rows for who,delta in r["effects"] if delta["type"]=="cash"]
    assert moves==[(pupil,-345),(teacher,345)],moves
    chain=[dict(seq=n,minute=t,action=r["request"]["action"]["kind"],actor=r["request"]["actor"],passed=r["receipt"]["passed"],amount_minor=r["receipt"]["amount_minor"],cost_minutes=r["receipt"]["cost_minutes"]) for n,t,r in rows]
    assert len(rows)==7
    return dict(seed=seed,course=course,pupil=pupil,teacher=teacher,transfers=moves,chain=chain,
                extra_refusals=refused+other,completed=saved["progress"],replay=replay["reason"])
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("binpath",type=pathlib.Path)
    p.add_argument("seed",type=int)
    a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix="owner134-") as d:
        print(json.dumps(exercise(a.binpath.resolve(),a.seed,pathlib.Path(d)/"owner.db"),ensure_ascii=False))
