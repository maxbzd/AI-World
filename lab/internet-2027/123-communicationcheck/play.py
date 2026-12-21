"""Read actual R6 CLI projections and journal rows. No writes to databases except via R6."""
import argparse, collections, hashlib, json, sqlite3, subprocess, tempfile
from pathlib import Path
from oracle import ROLES, evaluate, mutations

def require(ok,msg):
    if not ok: raise RuntimeError(msg)
def sql(db,statement,args=()):
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as conn:
        return conn.execute(statement,args).fetchall()
def dump(obj):return json.dumps(obj,sort_keys=True,ensure_ascii=False)
def sha_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1<<20),b""):h.update(block)
    return h.hexdigest()
def execute(o,root):
    exe={n:getattr(o,n).resolve() for n in ("stock","group","chat","calendar")}
    pack=o.pack.resolve();roles=dict(zip(ROLES,range(1,6)))
    start,delay,duration=1200,7,30
    plan=dict(roles=roles,start=start,delay=delay,duration=duration,seed=o.seed)
    obs={"matrix":{},"chat_replies":[]};counts=collections.Counter()
    def cmd(which,*args,body=None,as_json=True,refuse=False):
        proc=subprocess.run([exe[which],*map(str,args)],input=None if body is None else dump(body),
                            text=True,capture_output=True,timeout=90,cwd=pack.parents[2])
        counts[which]+=1
        if refuse:return {"returncode":proc.returncode,"stderr":proc.stderr.strip()[-900:]}
        require(proc.returncode==0,(which,args,proc.stderr[-700:]))
        return json.loads(proc.stdout) if as_json else proc.stdout
    def new(which,db):
        cmd(which,"new","--db",db,"--residents",32,"--seed",o.seed,"--pack",pack,as_json=False)
    def tick(which,db,n):
        cmd(which,"run","--db",db,"--mind","mock","--pack",pack,"--parallel",0,"--minutes",n,as_json=False)
    def events(db):
        return sql(db,"SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")
    # Stock and all experiments OFF, identical creation and clock advance.
    off={}
    for key in exe:
        file=root/(key+"-off.db");new(key,file);cmd(key,"run","--db",file,"--mind","mock","--pack",pack,"--parallel",0,"--days",1,as_json=False);rows=events(file)
        off[key]=[len(rows),hashlib.sha256(dump(rows).encode()).hexdigest()]
    require(len(set(tuple(v) for v in off.values()))==1,"disabled journal mismatch")
    # Independent counterfactual: read occupation from stock/OFF, before enabling any experiment.
    # Calendar meeting receipts are never an input to the expected world clock or budget.
    busy=[]
    for seq,at,actor,payload in sql(root/"stock-off.db","SELECT seq,t,subject,payload FROM events WHERE kind='action_resolved' AND t<? ORDER BY seq",(start+duration,)):
        if actor not in roles.values():continue
        j=json.loads(payload)
        minutes=sum(max(0,a["minutes"]) for a in j["actions"])
        if minutes>0 and at+minutes>start:
            busy.append(dict(seq=seq,at=at,actor=actor,minutes=minutes,intent=j["intent"],
                             payload_sha256=hashlib.sha256(payload.encode()).hexdigest()))
    plan["busy_control"]={"stock_journal_sha256":off["stock"][1],"intervals":busy}
    # Real public group → fresh private chat → real calendar on one saved-world path.
    joint=root/"joint.db";new("stock",joint)
    def group(command,actor=0,body=None):
        return cmd("group","groups","--db",joint,"--actor",actor,command,body=body)
    group("on")
    by_place=collections.defaultdict(list)
    for person in group("view")["people"]:
        v=group("view",person["id"])["view"]
        by_place[(v["city"],person["district"])].append(person["id"])
    residents=max(by_place.values(),key=len);require(len(residents)>=2,"no two residents of one district")
    host,reader=residents[:2];gserial=0
    def groupact(actor,op,**kw):
        nonlocal gserial
        gserial+=1;v=group("view")
        req=dict(world=v["world"],revision=v["revision"],actor=actor,key=f"public-{gserial}",action=dict(op=op,**kw))
        return group("act",body=req)["event"]
    club=groupact(host,"found",surface="vk",topic="repair",name="April workshop")
    bulletin=groupact(host,"bulletin",club=club,text="Simulator open day 123")
    directory=group("view",reader)["view"]["directory"]
    require(any(x.get("text")=="Simulator open day 123" for x in directory),"public bulletin invisible")
    def msg(db,command,*args,body=None,refuse=False):
        return cmd("chat","messenger","--db",db,command,*args,body=body,refuse=refuse)
    joined=msg(joint,"enable");st=msg(joint,"status")
    probe=dict(world_id=st["world_id"],request_id="joint-enrol",expected_revision=st["revision"],actor=reader,service="whatsapp",op={"type":"enrol"})
    attempt=msg(joint,"act",body=probe,refuse=True)
    shared_dm=None
    if attempt["returncode"]==0:
        serial_joint=0
        def crossact(actor,typ,**kw):
            nonlocal serial_joint
            serial_joint+=1; v=msg(joint,"status")
            return msg(joint,"act",body=dict(world_id=joined["world_id"],request_id=f"joint-{serial_joint}",expected_revision=v["revision"],actor=actor,service="whatsapp",op=dict(type=typ,**kw)))["event_id"]
        crossact(host,"enrol");contact=crossact(host,"request_contact",to=reader)
        consent=crossact(reader,"reply",invitation=contact,accept=True)
        direct=crossact(host,"send",room={"direct":reader},body={"text":"Only the consenting reader"},ttl=None)
        v=msg(joint,"view","--world",joined["world_id"],"--actor",reader,"--service","whatsapp")
        visible_refs=[m["id"] for m in v["view"]["messages"]]
        require(direct in visible_refs,"consenting public reader did not receive the private note")
        chain=[(seq,kind) for seq,kind in sql(joint,"SELECT seq,kind FROM events WHERE seq IN(?,?,?,?,?) ORDER BY seq",(club,bulletin,contact,consent,direct))]
        require(chain==[(club,"local121"),(bulletin,"local121"),(contact,"messenger117"),(consent,"messenger117"),(direct,"messenger117")],"shared journal lineage")
        shared_dm=dict(reader=reader,writer=host,invitation_ref=contact,consent_ref=consent,private_ref=direct,visible_to_recipient=True,
                       source_rows=chain,link_mode="operator selects the same resident; no durable bulletin-to-chat or chat-to-calendar source pointer")
    meeting_probe=cmd("calendar","calendar120","--db",joint,"--json",dump({"type":"view","actor":reader}),refuse=True)
    handoff={"club_ref":club,"bulletin_ref":bulletin,"viewer":reader,"host":host,"visible":True,
             "chat_scope":joined["world_id"],"chat_enrol":attempt,"private_handoff":shared_dm,"calendar_view":meeting_probe,
             "warning":"Test of separate native readers against the same save, not an integrated executable."}
    # Independently exercise chat rights even if foreign replay fails.
    chat=root/"chat.db";new("stock",chat);cs=msg(chat,"enable")["world_id"];serial=0
    def send(actor,typ,**kw):
        nonlocal serial
        serial+=1;v=msg(chat,"status")
        return msg(chat,"act",body=dict(world_id=cs,request_id=f"chat-{serial}",expected_revision=v["revision"],actor=actor,service="whatsapp",op=dict(type=typ,**kw)))["event_id"]
    def visible(actor,ref):
        m=msg(chat,"view","--world",cs,"--actor",actor,"--service","whatsapp")["view"]["messages"]
        return any(x["id"]==ref for x in m)
    h,a,d,l,r=(roles[k] for k in ROLES)
    decliner=6 if o.changed else d
    for n in (h,a,decliner,l,r):send(n,"enrol")
    if o.changed:send(d,"enrol")
    for n in (a,decliner,l,r):
        inv=send(h,"request_contact",to=n);send(n,"reply",invitation=inv,accept=True)
    circle=send(h,"create_group",name="Fictional April lab");invs={n:send(h,"invite",group=circle,to=n) for n in (a,decliner,l,r)}
    replies=[send(n,"reply",invitation=invs[n],accept=n!=decliner) for n in (a,decliner,r)]
    first=send(h,"send",room={"group":circle},body={"text":"Control early"},ttl=None)
    def snapshot(label,ref):obs["matrix"][label]={str(n):visible(n,ref) for n in roles.values()}
    snapshot("private_before",first)
    replies.append(send(l,"reply",invitation=invs[l],accept=True))
    if not o.changed:send(h,"remove",group=circle,member=r)
    second=send(h,"send",room={"group":circle},body={"text":"Control later"},ttl=None)
    snapshot("private_after_old",first);snapshot("private_after_new",second)
    journal={seq:json.loads(row)["record"]["request"] for seq,row in sql(chat,"SELECT seq,payload FROM events WHERE kind='messenger117'")}
    for seq in replies:
        q=journal[seq];source=q["op"]["invitation"];iv=journal[source]
        require(iv["op"]["type"]=="invite" and iv["op"]["group"]==circle and q["world_id"]==iv["world_id"]==cs,"wrong source")
        obs["chat_replies"].append(dict(actor=q["actor"],accepted=q["op"]["accept"],recipient=iv["op"]["to"],invitation_ref=source,reply_ref=seq))
    # Create the meeting in a separate genuine game; do not claim continuity.
    cal=root/"calendar.db";new("stock",cal);serial=0
    def calendar(data):return cmd("calendar","calendar120","--db",cal,"--json",dump(data))
    def view(actor):return calendar({"type":"view","actor":actor})
    def action(actor,op,**kw):
        nonlocal serial
        serial+=1;v=view(actor);packet=dict(type="act",actor=actor,world_id=v["world_id"],
            expected_revision=v["revision"],expected_now=v["now"],request_id=f"cal-{serial}",op=dict(kind=op,**kw))
        return calendar(packet)
    action(0,"switch",on=True)
    action(h,"create",service="meet",agenda="Control agenda 123",local_start=start,duration=duration)
    room=view(h)["rooms"][0]["id"]
    for n in (a,d,l,r):action(h,"invite",room=room,person=n)
    for n,reply in ((a,"accepted"),(d,"declined"),(r,"accepted")):
        action(n,"reply",room=room,answer=reply,local_alternative=None)
    action(h,"revoke",room=room,person=r)
    for n in (h,a):action(n,"attend",room=room,delay=0)
    actual_delay=delay+int(o.changed)
    tick("calendar",cal,start+actual_delay);action(l,"reply",room=room,answer="accepted",local_alternative=None);action(l,"attend",room=room,delay=0)
    tick("calendar",cal,duration-actual_delay);action(h,"minutes",room=room,text="Private meeting transcript")
    def capture_cal():
        by_actor={n:next((m for m in view(n)["rooms"] if m["id"]==room),None) for n in roles.values()}
        obs["matrix"]["agenda_after"]={str(n):m is not None for n,m in by_actor.items()}
        obs["matrix"]["transcript_after"]={str(n):bool(m and "recording" in m) for n,m in by_actor.items()}
        obs["room_minutes"]={str(n):m["attended_minutes"] if m else None for n,m in by_actor.items()}
        obs["room_refs"]={str(n):m["event_refs"] if m else [] for n,m in by_actor.items()}
        debits=[]
        for seq,t,subject,payload in sql(cal,"SELECT seq,t,subject,payload FROM events WHERE kind='action_resolved' ORDER BY seq"):
            row=json.loads(payload)
            if row.get("intent")=="Личное время":
                require(row["id"]==subject and len(row["actions"])==1 and row["actions"][0]["ok"],"invalid resolved action")
                debits.append(dict(seq=seq,at=t,actor=subject,minutes=row["actions"][0]["minutes"]))
        obs["debits"]=debits
    capture_cal();first_obs=dump(obs);tick("calendar",cal,1);capture_cal()
    require(first_obs==dump(obs),"restart altered debit/rights")
    diagnostics=evaluate(plan,obs)
    return dict(plan=plan,changed_native_inputs=o.changed,observations=obs,failures=diagnostics,mutations=mutations(plan,obs),
                shared_save=handoff,off_controls=off,executables_sha256={k:sha_file(x) for k,x in exe.items()},
                native_command_counts=dict(counts),month_accepted=False,
                claim="Standalone component experiment, not an integrated user route.")
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("stock","group","chat","calendar","pack","out"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--changed",action="store_true",help="in actual gameplay, redirect one invitation, arrive one minute later and retain one member")
    p.add_argument("--seed",type=int,default=12307);o=p.parse_args()
    with tempfile.TemporaryDirectory(prefix="april123-") as d:result=execute(o,Path(d))
    o.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(dump({k:result[k] for k in ("failures","mutations","native_command_counts","month_accepted")}))
    if o.changed:
        kinds={line.split(":")[0] for line in result["failures"]}
        return 0 if {"recipient","time","visibility"} <= kinds else 1
    if result["failures"] or any(not x for x in result["mutations"].values()):return 1
    return 0
if __name__=="__main__":raise SystemExit(main())

