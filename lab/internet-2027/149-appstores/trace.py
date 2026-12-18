"""A concise, reproducible journal-to-wallet trace from one synthetic R6 save."""
import argparse,json,tempfile
from pathlib import Path
from campaign import Owner,rows,run,route,seed_work
def trace(stock,exe,seed):
    with tempfile.TemporaryDirectory(prefix="app149-trace-") as tmp:
        p=Path(tmp)/"trace.db";run([stock,"new","--db",p,"--residents",16,"--seed",seed]);run([stock,"run","--db",p,"--days",7,"--mind","mock"]);seed_work(p);s=Owner(exe,p)
        money=lambda:{i:s.view(i)["mine"]["balance_minor"] for i in (1,2,3)}
        before=money();route(exe,p);after=money();events=[]
        for seq,t,k,_,raw in rows(p):
            if k!="appstores_v1":continue
            record=json.loads(raw)["record"];r=record["request"];act=r["intent"]
            if act["kind"] in ("open_shop","publish_note","release","install","switch","open_web","open_client","delist","recall","remove"):
                events.append({"seq":seq,"at":t,"resident":r["actor"],"work":r["product"]["work"],"operation":act["kind"],"channel":act.get("channel"),"version":act.get("version"),"approved_minor":r["approved_minor"],"paid_minor":record["paid_minor"]})
        assert sum(e["paid_minor"] for e in events)==24690 and before[2]-after[2]==12345
        return {"seed":seed,"before_minor":before,"after_minor":after,"page":"r6:work/1/149","known_unique":s.view()["shop"]["known_unique_users"],"events":events}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--stock",type=Path,required=True);p.add_argument("--exe",type=Path,required=True);p.add_argument("--seed",type=int,default=149001);a=p.parse_args();print(json.dumps(trace(a.stock.resolve(),a.exe.resolve(),a.seed),indent=2))
