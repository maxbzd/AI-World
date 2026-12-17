"""Controlled owner path. Acting residents are assigned, not spontaneous."""
import json,os,sqlite3,subprocess as sp,sys
from pathlib import Path
from serve import BIN,ROOT,cli

EX=BIN.parent/"examples"/"games128"
PUBLISH=dict(kind="publish",price_minor=12345,tutorial=[3,3,0],puzzle=[3,2,2],jammed=2)
BUY=dict(kind="buy",quoted_minor=12345)
PLAY=dict(kind="play",moves=[0,1,2])
def require(ok,*details):
    if not ok:raise RuntimeError(details)
def ex(db,action,n=None):
    cmd=[EX,action,str(Path(db).resolve())]
    if n is not None:cmd.append(str(n))
    return json.loads(sp.check_output(cmd,cwd=ROOT))
def journal(db):
    with sqlite3.connect(f"file:{Path(db).resolve()}?mode=ro",uri=True) as conn:
        return [(s,t,json.loads(body)) for s,t,body in conn.execute("SELECT seq,t,payload FROM events WHERE kind='game_v1' ORDER BY seq")]
def start(db,seed):
    w=ex(db,"new",seed)
    owner=next(r["id"] for r in w["people"] if any(v["id"]==1 and v["kind"]=="game" and v["title"]=="Три огня отлива" for v in r["works"]))
    others=[r["id"] for r in w["people"] if r["id"]!=owner]
    return owner,*others[:2]

def request(page,action):
    return dict(world_id=page["world_id"],expected_revision=page["revision"],expected_minute=page["now_minute"],
        request_id=f'owner-{page["revision"]+1}',actor=page["actor"],author=page["author"],
        work=page["work"],version=(page["page"] or {}).get("version",0),command=action)
class NoFreeSlot(RuntimeError):
    pass


class Demo:
    def __init__(self,db,owner,player,other):
        self.db=db
        self.owner,self.player,self.other=owner,player,other
        self.log=[]
    def get(self,id):
        return cli(self.db,self.owner,id)
    def do(self,id,action,ok=True):
        page=self.get(id)
        q=request(page,action)
        r=cli(self.db,self.owner,id,request=q)
        require(r["accepted"]==ok,action,r)
        require(r["revision"]==page["revision"]+int(ok),page["revision"],r)
        self.log.append({"actor":id,"kind":action["kind"],"at":page["now_minute"],**r})
        return r,q
    def wait(self,id,mode):
        for day in range(15):
            if self.get(id)["page"]["me"]["can_"+mode]:return day
            if day!=14:ex(self.db,"advance",1440)
        raise NoFreeSlot("no free time",id,mode)
    def route(self):
        a,b,c=self.owner,self.player,self.other
        self.do(a,PUBLISH)
        self.do(b,dict(kind="wish",enabled=True))
        self.do(b,dict(kind="wish",enabled=False))
        self.do(b,PLAY,False)
        self.wait(b,"trial")
        self.do(b,dict(kind="trial",moves=[0]))
        r,q=self.do(c,BUY)
        repeated=cli(self.db,a,c,request=q)
        require(repeated["reason"]=="replayed" and repeated["amount_minor"]==0 and r["event_refs"]==repeated["event_refs"])
        self.do(c,BUY,False)
        self.do(b,BUY); self.do(b,PLAY,False)
        self.do(c,dict(kind="review",recommend=True),False)
        self.wait(b,"play")
        require(self.do(b,PLAY)[0]["verdict"]=="jammed")
        ex(self.db,"advance",30)
        self.do(b,dict(kind="review",recommend=False))
        report=self.do(b,dict(kind="discuss",message="jam",parent=None))[0]["revision"]
        self.do(a,dict(kind="discuss",message="investigating",parent=report))
        self.do(a,dict(kind="repair",report=report))
        self.do(b,dict(kind="review",recommend=True),False)
        self.wait(b,"play")
        require(self.do(b,PLAY)[0]["verdict"]=="dawn")
        ex(self.db,"advance",30)
        self.do(b,dict(kind="review",recommend=True))
        page=self.get(None)["page"]
        require("me" not in page and page["store"]["buyers"]==2 and page["store"]["active_7d"]==1 and
            page["reviews"]==page["current_reviews"]=={"positive":1,"count":1},page)
        events=journal(self.db)
        require(len(events)==sum(int(x["accepted"]) for x in self.log))
        return dict(owner=a,player=b,second_buyer=c,commands=self.log,replay=repeated,
            public=page,records=[{"seq":seq,"minute":t,**e["record"]} for seq,t,e in events])
if __name__=="__main__":
    db=Path(sys.argv[1])
    seed=int(sys.argv[2])
    require(os.environ.get("AIWORLD_GAMES")=="1")
    demo=Demo(db,*start(db,seed))
    print(json.dumps(demo.route(),ensure_ascii=False,indent=2))
