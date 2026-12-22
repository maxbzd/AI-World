"""Controlled, NOT autonomous: prove historical edition and explicit repeat on the real shop engine."""
import argparse,sqlite3,hashlib,importlib.util,json,os,subprocess,tempfile
from pathlib import Path
from contextlib import closing
from productcheck import audit,need
from run import cli,digest,run

def test(game,stock,fixture,seed,*,inspect_copy=None):
    need(hashlib.sha256(fixture.read_bytes()).hexdigest()==FIXTURE,"wrong pinned #154 helper")
    spec=importlib.util.spec_from_file_location("upstream154_fixture",fixture)
    f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
    env=dict(os.environ,AIWORLD_APPSTORES="1");shop=game.with_name("aiworld-appstores")
    with tempfile.TemporaryDirectory(prefix="155-editions-") as td:
        db=Path(td)/"r6.db";cli(stock,"new","--db",db,"--seed",seed,"--residents",24)
        city,(owner,buyer,*_)=f.roles(db);f.seed_fixture(db,city,owner,buyer)
        def read(cmd,*args):return json.loads(cli(shop,"--db",db,cmd,"--owner",owner,"--work",773,*args,env=env))
        def action(actor,kind,refusal=None,approved=0,**params):
            v=read("view","--my",actor)
            q={"actor":actor,"request_id":f'e155-{v["revision"]}-{actor}-{kind}',"approved_minor":approved,
               "product":v["product"],"world_id":v["world_id"],"snapshot":v["snapshot"],
               "revision":v["revision"],"now":v["now"],"intent":{"kind":kind,**params}}
            p=subprocess.run([str(shop),"--db",str(db),"god","--actor",str(actor),"--confirm"],
                        text=True,input=json.dumps(q),env=env,capture_output=True,timeout=60)
            if refusal:
                need(p.returncode and refusal in p.stderr,"unexpected store refusal: "+p.stderr);return
            need(p.returncode==0,p.stderr);return json.loads(p.stdout)
        action(owner,"open_shop",price_minor=17)
        v1={"orchard":True,"droid":False,"min_level":1,"reminders":False}
        v2=dict(v1,min_level=2)
        released=[]
        for n,b in [(1,v1),(2,v2)]:
            released.append(action(owner,"release",version=n,build=b)["event_ref"])
            action(owner,"list",channel="app_store",version=n)
        purchase=action(buyer,"open_web",approved=17)
        run(game,db,1,False)
        again=action(buyer,"open_web")
        recalled=action(owner,"recall",version=1)["event_ref"]
        def sealed():
            with tempfile.TemporaryDirectory() as tmp:
                snapshot=Path(tmp)/"read.db"
                with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as src, closing(sqlite3.connect(snapshot)) as dst:
                    src.backup(dst)
                return audit(snapshot,game_bin=game,store_bin=shop)
        before=sealed();action(owner,"list",version=1,channel="app_store",refusal="Выпуск недоступен")
        a=read("edition","--version",1);b=read("edition","--version",2)
        for val,target,settings,old in [(a,1,v1,recalled),(b,2,v2,None)]:
            need((val["version"],val["requirements"],val["released_seq"],val["recalled_seq"])==
                 (target,settings,released[target-1],old),"edition lost historical identity")
        need(a["listed_in"]==[] and b["listed_in"]==["app_store"],"recalled edition still on shelf")
        need(digest(sealed())==digest(before),"reading history or refusal changed world")
        rows=before["storefronts"]
        need(len(rows)==1 and rows[0]["repeat_different_days"]==1 and not before["projects"],"assigned return misattributed")
        need(purchase["new_charge_minor"]==17 and again["new_charge_minor"]==0,"double or missing charge")
        if inspect_copy:inspect_copy(db)
        return {"seed":seed,"assigned_source_publication":True,"manually_confirmed_return":True,
                "old_and_new_release_seqs":released,"v1_recall_seq":recalled,
                "old_new_min_level":[a["requirements"]["min_level"],b["requirements"]["min_level"]],
                "explicit_opens":rows[0]["visit_refs"],"distinct_day_returns":rows[0]["repeat_different_days"],
                "opening_charges":[purchase["new_charge_minor"],again["new_charge_minor"]],
                "recall_preserves_history":True,"unrelated_to_natural_founding":True}

FIXTURE="f9e9f4ec1230858a70b36daa6e47085328f245ecb908e152ccd32566a1145ba6"
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ["game","stock","fixture"]:p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--seed",type=int,required=True);a=p.parse_args()
    print(json.dumps(test(a.game.resolve(),a.stock.resolve(),a.fixture.resolve(),a.seed),indent=2))
