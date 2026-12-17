"""Open, local structured-program recorder. No dynamic dispatch from free text."""
import hashlib, json, math, re, sqlite3, subprocess
from collections import Counter
from pathlib import Path
BASE="ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
FMT="213b0c311d43d9e4e118c4194d90b493cf4de68e"
def canonical(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(",",":"))
def digest(v):return hashlib.sha256(canonical(v).encode()).hexdigest()
def strict(raw):
    def pairs(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise ValueError("duplicate_key")
            d[k]=v
        return d
    def fail(_):raise ValueError("bad_number")
    def finite(token):
        value=float(token)
        return value if math.isfinite(value) else fail(token)
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=fail,parse_float=finite)
class Rejected(ValueError):pass
def must(cond,reason):
    if not cond:raise Rejected(reason)
def keys(o,fields):must(type(o) is dict and set(o)==set(fields.split()),"fields")
def string(v,n):must(type(v) is str and 0<len(v.strip())<=len(v)<=n,"text")
def number(v,lo,hi):must(type(v) is int and lo<=v<=hi,"integer")
def ident(v):must(type(v) is str and re.fullmatch("[a-z][a-z0-9_-]{0,31}",v) is not None,"id")
def checked(proposal):
    keys(proposal,"title goal stop steps")
    string(proposal["title"],150);string(proposal["goal"],220)
    must(proposal["stop"] in ("none","decline","quiet"),"stop")
    ns=proposal["steps"]
    must(type(ns) is list and len(ns)<=32,"node_bound")
    must(bool(ns)==(proposal["stop"]=="none"),"stop_conflict")
    nodes={}
    for n in ns:
        keys(n,"id op args after")
        ident(n["id"]);ident(n["op"]);must(n["id"] not in nodes,"duplicate_node");nodes[n["id"]]=n
        deps=n["after"];must(type(deps) is list and len(deps)<=8,"dependency_bound")
        for dep in deps:ident(dep)
        must(len(set(deps))==len(deps),"duplicate_dep")
        op,args=n["op"],n["args"]
        if op=="message":
            keys(args,"to text");number(args["to"],2,4);string(args["text"],300)
        elif op=="plan":
            keys(args,"goal next days");string(args["goal"],150);string(args["next"],150);number(args["days"],1,3650)
        elif op=="transfer":
            keys(args,"owner to amount_minor");number(args["owner"],1,4);number(args["to"],2,4);number(args["amount_minor"],1,100000000)
            must(args["owner"]==1,"not_wallet_owner")
        elif op=="invite":
            keys(args,"with title brief");number(args["with"],2,2);string(args["title"],70);string(args["brief"],220)
        elif op in ("await_peer","contribute"):
            keys(args,"invite" if op=="await_peer" else "invite entry minutes");ident(args["invite"])
            if op=="contribute":
                string(args["entry"],360);must(type(args["minutes"]) is int and args["minutes"] in (30,60,90,120),"effort")
        else:raise Rejected("unsupported:"+op)
    order=[];ancestors={};remaining=dict(nodes)
    while remaining:
        for n in remaining.values():must(all(d in nodes for d in n["after"]),"unknown_dependency")
        ready=sorted(k for k,n in remaining.items() if set(n["after"])<=set(ancestors))
        must(ready,"cycle")
        for k in ready:
            n=remaining.pop(k);ancestors[k]=set(n["after"]).union(*(ancestors[d] for d in n["after"]))
            if n["op"] in ("await_peer","contribute"):
                ref=n["args"]["invite"];must(ref in ancestors[k] and nodes[ref]["op"]=="invite","unbound_invite")
                if n["op"]=="contribute":
                    must(any(nodes[d]["op"]=="await_peer" and nodes[d]["args"]["invite"]==ref for d in ancestors[k]),"missing_consent_gate")
            order.append(n)
    return order
def cost(n):
    op,a=n["op"],n["args"]
    if op=="message":return 3+len(a["text"])//30
    if op=="contribute":return a["minutes"]
    return {"plan":5,"transfer":10,"invite":25,"await_peer":25}[op]
def structure(order):
    # For these open traces: labeled causal DAG with edge multiplicity, semantic
    # object roles and recursively named ancestors. Excludes node IDs and wording.
    names={};labels=[]
    for n in order:
        a=n["args"];roles={k:v for k,v in a.items() if k in ("owner","to","with","amount_minor","days","minutes")}
        if "invite" in a:roles["invite"]=names[a["invite"]]
        names[n["id"]]=digest([n["op"],roles,sorted(names[d] for d in n["after"])])
        labels.append(names[n["id"]])
    return digest(sorted(labels))
def actors(s):return {a["id"]:a for a in s["actors"]}
def projects(s):return {p["id"]:p for p in s["projects"]}
def primitive(n,bindings,peer):
    op,a=n["op"],n["args"]
    if op=="await_peer":
        if peer is None:raise Rejected("peer_unavailable")
        must(type(peer) is bool,"peer_fixture")
        return 2,dict(kind="project_reply",project=bindings[a["invite"]],accept=peer)
    if op=="contribute":return 1,dict(kind="contribute",project=bindings[a["invite"]],entry=a["entry"],minutes=a["minutes"])
    if op=="transfer":return 1,dict(kind="transfer",to=a["to"],amount_minor=a["amount_minor"])
    if op=="message":return 1,dict(kind="message",**a)
    if op=="plan":return 1,dict(kind="plan",to=None,**a)
    return 1,dict(kind="collaborate",**a)
def prove(before,after,actor,p,ev):
    """Use reopened state AND canonical event, not narrative or submitted claims."""
    must(before["seed"]==after["seed"] and before["clock"]==after["clock"],"world_binding")
    seq,t,kind,subject,payload=ev
    must(kind=="action_resolved" and t==before["clock"] and subject==actor,"event_identity")
    e=strict(payload)
    must(e["type"]=="action_resolved" and e["id"]==actor and e["intent"]=="open-220-control" and len(e["actions"])==1,"event_identity")
    a=e["actions"][0];must(a["primitive"]==p,"wrong_primitive")
    old,new=actors(before),actors(after);must(old.keys()==new.keys(),"actor_set")
    expected={i:0 for i in old}
    if p["kind"]=="transfer" and a["ok"]:
        expected[actor]=-p["amount_minor"];expected[p["to"]]=p["amount_minor"]
    must(all(new[i]["cash"]-old[i]["cash"]==v for i,v in expected.items()),"wallet_delta")
    must(type(a["ok"]) is bool and type(a["minutes"]) is int,"event_types")
    if not a["ok"]:
        must(before["actors"]==after["actors"] and before["projects"]==after["projects"],"rejected_side_effect")
        return "rejected",None,a["minutes"]
    p_kind=p["kind"]
    if p_kind in ("message","transfer","plan"):must(before["projects"]==after["projects"],"unexpected_project")
    for who in old:
        if not (p_kind=="plan" and who==actor):
            must(new[who]["plans"]==old[who]["plans"],"unexpected_plan")
        if p_kind=="message" and who!=p["to"] or p_kind in ("transfer","plan"):
            must(new[who]["inbox"]==old[who]["inbox"],"unexpected_delivery")
    op=p["kind"];binding=None
    if op=="message":
        b=old[p["to"]]["inbox"];v=new[p["to"]]["inbox"]
        must(v==b+[dict(text=p["text"],at=t,**{"from":actor})],"delivery")
    elif op=="plan":
        b=old[actor]["plans"];v=new[actor]["plans"]
        must(len(v)==len(b)+1 and v[:-1]==b and v[-1]["goal"]==p["goal"] and v[-1]["next"]==p["next"] and v[-1]["to"] is None and v[-1]["due"]==t+1440*p["days"],"agenda")
    elif op=="collaborate":
        b,v=projects(before),projects(after);extra=set(v)-set(b)
        must(len(extra)==1 and all(v[i]==j for i,j in b.items()),"invite_delta")
        binding=extra.pop();j=v[binding]
        must(j["status"]=="invited" and j["team"]==[actor,p["with"]] and j["title"]==p["title"] and j["brief"]==p["brief"],"invite_delta")
    elif op in ("project_reply","contribute"):
        b=projects(before)[p["project"]];j=projects(after)[p["project"]]
        must(j["team"]==b["team"],"team")
        if op=="project_reply":
            must(actor==b["team"][1] and b["status"]=="invited" and j["status"]==("active" if p["accept"] else "declined"),"consent")
        else:
            v=j["entries"];must(b["status"]=="active" and actor in j["team"] and len(v)==len(b["entries"])+1 and v[:-1]==b["entries"] and v[-1]["author"]==actor and v[-1]["text"]==p["entry"] and v[-1]["minutes"]==p["minutes"] and j["effort"][0]-b["effort"][0]==p["minutes"],"contribution")
    elif op!="transfer": raise Rejected("unverified")
    return "confirmed",binding,a["minutes"]
class Core:
    def __init__(self,exe,pack,path,seed):self.exe,self.pack,self.path,self.seed=map(str,(exe,pack,path,seed))
    def call(self,verb,data=None):
        run=subprocess.run([self.exe,self.pack,verb,self.path,self.seed],input=canonical(data) if data else None,
                           capture_output=True,text=True,check=True,timeout=20)
        return strict(run.stdout)
    def events(self,seq):
        db=sqlite3.connect(Path(self.path).resolve().as_uri()+"?mode=ro",uri=True)
        try:return db.execute("select seq,t,kind,subject,payload from events where seq>? order by seq",(seq,)).fetchall()
        finally:db.close()
def record(exe,pack,directory,case,seed,corrupt=False):
    ident(case["id"]);number(seed,0,2**63-1)
    ctx=case["context"];keys(ctx,"observation minutes cash peer");string(ctx["observation"],2000)
    number(ctx["minutes"],0,1440);number(ctx["cash"],0,10**12)
    must(ctx["peer"] is None or type(ctx["peer"]) is bool,"peer_fixture")
    path=directory/(case["id"]+".sqlite");must(not path.exists(),"existing_world")
    core=Core(exe,pack,path,seed);initial=state=core.call("init");seq=core.events(0)[-1][0]
    proposal=case["proposal"];context=case["context"];out={"case_id":case["id"],"world_seed":seed,"actor":"rules" if "facts" in case else "fixture","engine_sha":BASE,
      "observation":context["observation"],"goal":proposal["goal"],"goal_source":case["goal_origin"],"observed_facts":case.get("facts",{}),
      "proposal":proposal,"bounds":{"deadline_minutes":context["minutes"],"spend_minor":context["cash"]},
      "before":initial["digest"],"events":[],"status":None,"causal_signature":None}
    out["attempted_nodes"]=[]
    used=0;cash=0;bindings={}
    try:
        order=checked(proposal);out["causal_signature"]=structure(order) if order else None
        for node in order:
            actor,p=primitive(node,bindings,context["peer"])
            must(used+cost(node)<=context["minutes"],"deadline")
            if p["kind"]=="transfer":
                amount=p["amount_minor"]
                must(cash+amount<=context["cash"] and actors(state)[actor]["cash"]>=amount,"cash_limit")
            out["attempted_nodes"].append(node["id"]);old=state;core.call("apply",{"actor":actor,"primitive":p});state=core.call("read")
            events=core.events(seq);must(len(events)==1 and events[0][0]==seq+1,"event_count")
            if corrupt and p["kind"]=="message":state["actors"][1]["inbox"]=[]
            verdict,bind,minutes=prove(old,state,actor,p,events[0]);seq=events[0][0]
            must(0<=minutes<=cost(node),"cost_disagreement");used+=minutes
            out["events"].append({"node":node["id"],"actor":actor,"decision_source":"separate_peer_fixture" if actor==2 else out["actor"],
                "typed_primitive":p,"seq":seq,"event_hash":digest(strict(events[0][-1])),"reopened_state":state["digest"],"verdict":verdict,"minutes":minutes})
            if verdict!="confirmed":raise Rejected("engine_rejected")
            if bind is not None:bindings[node["id"]]=bind
            if p["kind"]=="transfer":cash+=amount
            if p["kind"]=="project_reply" and not p["accept"]:raise Rejected("peer_declined")
        out["status"]="confirmed_primitives" if order else proposal["stop"]
    except Rejected as e:
        out["status"]="stopped";out["reason"]=str(e)
    out.update(after=core.call("read")["digest"],spent_minor=cash,minutes=used)
    return out
