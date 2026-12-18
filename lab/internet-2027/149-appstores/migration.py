"""Optional migration from the price-checked pre-snapshot Draft binary (fa2edbe)."""
import argparse,json,tempfile
from pathlib import Path
from campaign import Owner,seed_work,run,rows
def check(pre,post,stock):
    with tempfile.TemporaryDirectory(prefix="app149-migrate-") as d:
        p=Path(d)/"synthetic.db";run([stock,"new","--db",p,"--seed",149001,"--residents",16]);seed_work(p)
        old=Owner(pre,p);n=0
        def legacy(actor,k,amount,**options):
            nonlocal n
            v=old.view();n+=1
            return dict(world_id=v["world_id"],revision=v["revision"],now=v["now"],product={"owner":1,"work":149},actor=actor,approved_minor=amount,request_id=f"old-{n}",intent=dict(kind=k,**options))
        old.send(legacy(1,"open_shop",0,price_minor=12345));q=legacy(2,"open_web",12345);receipt=old.send(q)
        new=Owner(post,p);before=rows(p);balance=new.view(2)["mine"]["balance_minor"];assert new.send(q)["event_ref"]==receipt["event_ref"] and before==rows(p)
        nq=new.request(2,"open_web");new.reject({k:v for k,v in nq.items() if k!="snapshot"});assert new.send(nq)["new_charge_minor"]==0
        assert new.view(2)["mine"]["balance_minor"]==balance and new.view()["shop"]["known_unique_users"]==1
        print(json.dumps({"old_event":receipt["event_ref"],"old_retry_new_charge":0,"new_open_charge":0,"unchanged_balance_minor":balance,"unique":1}))
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--pre",type=Path,required=True);ap.add_argument("--post",type=Path,required=True);ap.add_argument("--stock",type=Path,required=True);a=ap.parse_args();check(a.pre.resolve(),a.post.resolve(),a.stock.resolve())
