"""Compose real independently pinned modules in one disposable save. No production cross-import."""
import json, pathlib, sqlite3, subprocess, tempfile, sys
b=pathlib.Path(sys.argv[1]).resolve()
def run(args,q=None):
    cp=subprocess.run([str(x) for x in args],input=json.dumps(q) if q is not None else None,text=True,capture_output=True,timeout=90,check=True)
    return json.loads(cp.stdout.strip().splitlines()[-1]) if cp.stdout.strip() else {}
with tempfile.TemporaryDirectory() as d:
    db=pathlib.Path(d)/"joint.db"
    card=run([b/"examples/founders85",db,"compose","137085","lab/world-v7-social/85-founders/new.json"])
    def team(q):return run([b/"aiworld-teamwork",db],q)
    def task(a,op):
        v=team(dict(method="view",actor=a))
        return team(dict(method="act",actor=a,scope=v['scope'],key="team"+str(v['rev']),world_rev=v['world_rev'],rev=v['rev'],op=op))['seq']
    task(0,dict(type="enable"))
    space=task(1,dict(type="create",title="Сопровождение продукта"))
    doc=task(1,dict(type="document",space=space,title="Критерий проверки",text="Нужен подсчёт для игрового продукта №"+str(card["app_id"])))
    def soft(q):return run([b/"aiworld","software","--db",db,"--request",json.dumps(q)])
    def op(a,p,k,**kw):
        v=soft(dict(method="view",actor=a));return soft(dict(method="act",scope=v['scope'],actor=a,
            request_id="software"+str(v['revision']),expected_revision=v['revision'],project=p,op=dict(kind=k,**kw)))['event_seq']
    p=op(1,0,"create",title="Проверка требования №"+str(doc),private=True)
    op(1,p,"invite",resident=2);op(2,p,"join");i=op(1,p,"issue",needed="count")
    v=op(2,p,"submit",issue=i,features=["count"]);op(1,p,"review",version=v,approve=True)
    op(1,p,"preview",version=v);op(1,p,"test",version=v);op(1,p,"release",version=v);op(3,p,"install",version=v)
    obs=soft(dict(method="view",actor=3))
    val=soft(dict(method="run",scope=obs["scope"],actor=3,product=p,capability="count",input=[5,5,10]))
    assert val["value"]==3 and not obs["repositories"]
    run([b/"examples/founders85",db,"validate"])
    assert str(doc) in json.dumps(team(dict(method="view",actor=1)))
    with sqlite3.connect(db) as cx: groups=dict(cx.execute("select kind,count(*) from events group by kind"))
    print(json.dumps(dict(founders_app=card["app_id"],team_doc=doc,software_repo=p,installed_version=v,feature_result=val["value"],native_groups=groups)))
