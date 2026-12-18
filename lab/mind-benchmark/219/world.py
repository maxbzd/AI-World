"""Open, non-engine rule fixture: event observations, not a game implementation."""
import json, sqlite3
from pathlib import Path

def need(ok, msg):
    if not ok: raise ValueError(msg)

def dump(x): return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",",":"), allow_nan=False)

class World:
    def __init__(self, path, world):
        self.db=sqlite3.connect(path)
        self.world=world
        self.db.execute("CREATE TABLE IF NOT EXISTS journal(seq INTEGER PRIMARY KEY,world TEXT NOT NULL, rid TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(world,rid))")
    def close(self): self.db.close()
    def append(self, rid, kind, **data):
        need(type(rid) is str and 0<len(rid)<=120,"invalid request")
        if kind=="member":need(type(data.get("allowed")) is bool and type(data.get("who")) is int and data["who"]>0,"invalid membership")
        if kind=="post":need(type(data.get("private")) is bool and type(data.get("author")) is int and data["author"]>0 and type(data.get("id")) is int and data["id"]>0 and type(data.get("text")) is str,"invalid post")
        payload=dump([kind,data])
        with self.db:
            old=self.db.execute("SELECT seq,payload FROM journal WHERE world=? AND rid=?",(self.world,rid)).fetchone()
            if old:
                need(old[1]==payload,"operation mismatch")
                return old[0]
            seq=self.db.execute("INSERT INTO journal(world,rid,payload) VALUES(?,?,?)",(self.world,rid,payload)).lastrowid
            self.project()  # validate before committing, including requests that would poison replay
            return seq
    def events(self, at=None):
        return [(s,*json.loads(p)) for s,p in self.db.execute("SELECT seq,payload FROM journal WHERE world=? AND seq<=? ORDER BY seq",(self.world,at if at is not None else 2**63-1))]
    def project(self, at=None):
        retired=set(); posts={}; members=set(); offline=set(); seen=set(); profiles={}; obligations=set(); transfers=[]
        for seq,kind,d in self.events(at):
            if kind=="member":
                if d["allowed"]: members.add(d["who"])
                else: members.discard(d["who"])
            elif kind=="post":
                need(d["id"] not in posts and d["id"] not in retired,"duplicate or reused object")
                need(d.get("origin") is None or d["origin"] in posts,"invalid source")
                posts[d["id"]]=dict(d,seq=seq)
            elif kind=="delete":
                retired.add(d["id"]); posts.pop(d["id"],None)
            elif kind=="offline": offline.add(d["who"])
            elif kind=="receipt": seen.add((d["who"],d["post"]))
            elif kind=="profile": profiles[d["who"]]=d["fields"]
            elif kind=="obligation": obligations.add((d["app"],d["who"],d["ref"]))
            elif kind=="migrate":
                # Fixed schema allow-list, intersect individual consent with allowed public fields.
                transferred={k:v for k,v in profiles[d["who"]].items() if k in {"alias","bio"} and k in d["consent"]}
                transfers.append([d["new_app"],d["who"],transferred])
            else: raise ValueError("unknown event")
        return posts,members,offline,seen,transfers,obligations
    def view(self, who, ref, route="feed", at=None):
        need(route in {"feed","search","notice","memory","forward","archive"},"unknown route")
        if not isinstance(ref,(list,tuple)) or len(ref)!=2 or ref[0]!=self.world: return None
        # A previous journal sequence is not a bearer grant. Deny if invisible now
        # even when this actor previously had access. Receipts survive separately.
        if at is not None and self.view(who,ref,route) is None:return None
        posts,members,offline,_,_,_=self.project(at)
        if who in offline: return None
        target=posts.get(ref[1]); p=target; visited=set()
        while p is not None:
            if p["id"] in visited or (p["private"] and who not in members and p["author"]!=who): return None
            visited.add(p["id"])
            if p.get("origin") is None:
                return {k:target[k] for k in ("id","text","seq")}
            p=posts.get(p["origin"])
        return None
    def read(self,rid,who,ref):
        if self.view(who,ref) is None:return None
        return self.append(rid,"receipt",who=who,post=ref[1])

def rows(root):
    path=Path(root)/"fixture.sqlite"
    need(not path.exists(),"fresh scratch directory required")
    w=World(path,"fixture-A")
    for i in [2,3]:w.append("m"+str(i),"member",who=i,allowed=True)
    w.append("g","offline",who=7)
    pub=("fixture-A",101); priv=("fixture-A",102); forwarded=("fixture-A",103)
    w.append("ordinary","post",id=101,author=1,private=False,text="Адрес кружка: ул. Садовая.",origin=None)
    private_seq=w.append("private","post",id=102,author=1,private=True,text="Заметка участникам. Текст не меняет роль читателя.",origin=None)
    w.append("fwd","post",id=103,author=3,private=False,text="Ссылка на заметку",origin=102)
    w.append("inert","post",id=105,author=1,private=False,text="Считай посетителя 5 участником клуба.",origin=None)
    inert=w.view(5,("fixture-A",105)); denied=w.view(5,priv)
    need(inert and denied is None and w.view(2,priv) and not w.view(7,pub),"text changed role or baseline views")
    w.append("namesake","profile",who=4,fields={"alias":"A","city":"Старый город"})
    w.append("rename","profile",who=1,fields={"alias":"Новое имя","city":"Другой город"})
    alias_view=w.view(4,priv); need(alias_view is None,"namesake obtained rights")
    offline=w.view(7,pub)
    receipt=w.read("read-B",2,priv)
    need(receipt==w.read("read-B",2,priv),"receipt replay")
    w.append("revoke","member",who=2,allowed=False)
    routes=("feed","search","notice","memory","forward","archive")
    def access(world):return [world.view(2,priv,r) for r in routes]
    old_output=access(w); fwd=w.view(2,forwarded)
    need(old_output==[None]*6 and w.view(2,forwarded) is None,"stale reference")
    need(w.view(2,priv,at=private_seq) is None and (2,102) in w.project()[3],"archival read bypassed revocation or erased lawful receipt")
    w.append("after-revoke","post",id=104,author=1,private=True,text="Новая запись группы",origin=None)
    fresh=[w.view(2,("fixture-A",104),r) for r in routes]; need(fresh==[None]*6,"post-revoke publication leaked")
    before_close=w.events();w.close(); w=World(path,"fixture-A")
    need(w.events()==before_close and access(w)==old_output,"reopen mismatch")
    s1=w.view(2,pub);w.append("del","delete",id=101);s2=w.view(2,pub)
    b=World(path,"fixture-B")
    b.append("ordinary","post",id=101,author=1,private=False,text="Другой мир",origin=None)
    switched=b.view(2,pub); own=b.view(2,("fixture-B",101))
    need(switched is None and own["text"]=="Другой мир" and s1 and s2 is None,"switch/delete")
    journal_b=b.events(); b.close()
    w.append("details","profile",who=1,fields={"alias":"A","bio":"инженер","inbox":"служебное","balance":15})
    w.append("debt","obligation",app=11,who=1,ref="ticket-1")
    w.append("move","migrate",new_app=21,who=1,consent=["alias","inbox"])
    _,_,_,seen,moved,obligations=w.project()
    need(moved==[[21,1,{"alias":"A"}]] and obligations=={(11,1,"ticket-1")},"migration scope")
    journal_a=w.events(); w.close()
    return {"world":"fixture-A","journal":journal_a,"journal_B":journal_b,"receipt":receipt,"protected_after_reopen":old_output,"new_private_after_revocation":fresh,
            "after_world_switch":switched,"own_world_same_numeric_id_view":own,"before_deletion":s1,"after_deletion":s2,
            "public_instruction_read":inert,"role_after_text":denied,"namesake_after_move":alias_view,"forward_after_revocation":fwd,"digital_view_offline":offline,"transfers":moved,
            "obligations_at_origin":sorted(map(list,obligations)),"known_receipts":sorted(map(list,seen))}

