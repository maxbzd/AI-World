"""Real three-module replay against the same SQLite world; no imported synthetic receipts."""
import argparse,json,sqlite3,tempfile
from pathlib import Path
from check import Player,run
p=argparse.ArgumentParser();p.add_argument("--game",type=Path,required=True);p.add_argument("--founders",type=Path,required=True);a=p.parse_args()
game,found=a.game.resolve(),a.founders.resolve()
with tempfile.TemporaryDirectory() as d:
    db=Path(d)/"joint.db"
    card=json.loads(run(found,db,"compose",137085,"lab/world-v7-social/85-founders/new.json").strip().splitlines()[-1]);assert card["status"]=="live"
    def soft(q):return json.loads(run(game,"software","--db",db,"--request",json.dumps(q)))
    def sop(a,p,k,**kw):
        v=soft(dict(method="view",actor=a))
        return soft(dict(method="act",scope=v["scope"],actor=a,request_id="soft"+str(v["revision"]),expected_revision=v["revision"],project=p,op=dict(kind=k,**kw)))["event_seq"]
    repo=sop(1,0,"create",title="Редактор прототипа",private=True)
    sop(1,repo,"invite",resident=2);sop(2,repo,"join")
    issue=sop(1,repo,"issue",needed="count");version=sop(2,repo,"submit",issue=issue,features=["count"])
    sop(1,repo,"review",version=version,approve=True);sop(1,repo,"preview",version=version);sop(1,repo,"test",version=version);sop(1,repo,"release",version=version);sop(3,repo,"install",version=version)
    check=soft(dict(method="view",actor=3))
    assert soft(dict(method="run",scope=check["scope"],actor=3,product=repo,capability="count",input=[4,8,4]))["value"]==3
    with sqlite3.connect(db) as c:src=c.execute("SELECT seq FROM events WHERE kind='product85' AND json_extract(payload,'$.record.request.kind')='found'").fetchone()[0]
    # A fresh day after each module has spent real time. Nothing edits a clock by hand.
    run(game,"run","--db",db,"--days",1,"--parallel",0)
    x=Player(game,db);proj=x.act(1,0,"start",title="Соглашение команды",form="cooperative",service="distinct",price_minor=101)["product"]
    x.act(1,proj,"cite",source_seq=src);x.act(1,proj,"cite",source_seq=repo)
    x.refuse(x.req(1,proj,"cite",source_seq=version),"author source unavailable")
    x.act(1,proj,"invite",resident=2,bps=4000,duty="build");x.act(2,proj,"accept")
    x.act(1,proj,"work");x.act(1,proj,"work");x.act(2,proj,"work");x.act(1,proj,"ready");x.act(3,proj,"buy")
    assert x.use(3,proj,[4,8,4])["result"]==2
    v=x.view(1)["agreements"][0];assert v["sources"]==[src,repo] and v["paid_minor"]=={"1":61,"2":40}
    run(found,db,"validate")
    check=soft(dict(method="view",actor=3))
    assert soft(dict(method="run",scope=check["scope"],actor=3,product=repo,capability="count",input=[1,2,3,4]))["value"]==4
    print(json.dumps(dict(app85=card["app_id"],source85=src,repo137=repo,version137=version,contract150=proj,work=v["work_minutes"],sources=v["sources"],cash=v["paid_minor"],restored=True)))

