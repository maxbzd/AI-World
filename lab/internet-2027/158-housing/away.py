"""Known negative R6 fixture: inspect the real trip, then attempt preview + confirmation after reopen."""
import argparse
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import owner
from measure import history


def check(stock, bins, root):
    owner.args=argparse.Namespace(bin=bins)
    stock_db=root/"old.db"
    db=root/"copy.db"
    for argv in (["new","--seed","158014","--residents","16"], ["run","--days","7","--mind","mock"]):
        subprocess.run([stock,*argv,"--db",stock_db],stdout=subprocess.DEVNULL,check=True)
    before=history(stock_db)
    sample=json.loads(subprocess.check_output([bins/"examples/housing158_lab",stock_db,db,"setup"]))
    a=sample["actors"]
    q={"dates":{"start":a["now"]+1440,"end":a["now"]+4320},"stay":"visit","city":"kyiv","district":a["to"]}
    def catalog(): return owner.invoke(db,["search"],q)
    def request(c, who, key, action):
        return dict(world_id=c["world_id"],expected_revision=c["revision"],now_minute=c["now_minute"],actor=who,request_id=key,action=action)
    origin=[]
    with sqlite3.connect("file:"+str(db)+"?mode=ro",uri=True) as conn:
        for seq,t,payload in conn.execute("select seq,t,payload from events where kind='action_resolved' and subject=? order by seq",(a["guest"],)):
            for act in json.loads(payload)["actions"]:
                p=act["primitive"]
                if act["ok"] and p["kind"]=="travel" and t<=a["now"]<t+1440*p["days"]:
                    origin.append(dict(seq=seq,t=t,days=p["days"],city=p["city"]))
    assert a["guest"]==6 and origin==[dict(seq=76,t=4004,days=7,city="warsaw")],origin
    for name,rate,deposit in (("airbnb",6000,345),("booking",5100,5000)):
        cmd=request(catalog(),a["owner"],name,dict(kind="list",property=a["property"],
            terms=dict(stay="visit",service=name,nightly_minor=rate,deposit_minor=deposit)))
        assert owner.invoke(db,["god","--actor",str(a["owner"]),"--confirm"],cmd)["accepted"]
    c=catalog()
    assert len(c["quotes"])==2
    r=request(c,a["guest"],"away",dict(kind="reserve",quote=c["quotes"][0]))
    saved=history(db)
    reasons=[owner.invoke(db,["god","--actor",str(a["guest"]),*flags],r,success=False) for flags in ([],["--confirm"],["--confirm"])]
    assert len(set(reasons))==1 and "наниматель" in reasons[0],reasons
    assert history(db)==saved and catalog()==c and history(stock_db)==before
    return dict(seed=158014,guest=a["guest"],trip=origin[0],now=a["now"],refusals=len(reasons),
                catalog_revision=c["revision"],history_sha256=saved["sha256"],rows=saved["rows"],
                matches_reopened=True,new_bookings=0,change_minor=0)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--stock",type=Path,required=True)
    p.add_argument("--bin",type=Path,required=True)
    a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix="housing158-away-") as folder:
        print(json.dumps(check(a.stock.resolve(),a.bin.resolve(),Path(folder)),ensure_ascii=False))
