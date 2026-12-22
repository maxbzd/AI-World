"""Independent September observer. Reads one isolated concert experiment, never a production save."""
from collections import Counter
from dataclasses import dataclass
import json

class Mismatch(ValueError):
    pass

def demand(ok, reason):
    if not ok:
        raise Mismatch(reason)

@dataclass(frozen=True)
class Appointment:
    host: int
    artist: int
    guest: int
    distant: int
    city: str
    district: str
    start: int=120
    duration: int=45
    price: int=1001

# This oracle is intentionally narrower than a generic R6 interpreter. Unknown changes in
# the controlled early appointment window are not evidence of success.
PUBLIC={"id","title","service","host","artist","work","city","district","venue","start","minutes","capacity","price_minor","sold","revision","confirmed","phase","own","invited_by","attended"}
SETTLE="Расчёт концерта"
OPERATE="Операция афиши"
def verify_projection(p,role):
    extras={"reserve_minor","income_minor"} if role=="host" else set()
    demand(type(p) is dict and set(p)==PUBLIC|extras,"projection schema")
    for key in "id host artist start minutes capacity price_minor sold revision attended".split()+list(extras):
        demand(type(p[key]) is int and p[key]>=0, "projection schema: "+key)
    for key in ("title","service","city","district","venue","phase"):
        demand(type(p[key]) is str,"projection schema: "+key)
    demand(type(p["confirmed"]) is bool and (p["work"] is None or type(p["work"]) is int),"projection schema")
    inv=p["invited_by"];demand(inv is None or (type(inv) is list and all(type(a) is int for a in inv)), "projection schema: invitations")
    ticket=p["own"]
    if ticket is not None:
        demand(type(ticket) is dict and set(ticket)=={"seat","version","refund"} and type(ticket["seat"]) is str and all(type(ticket[k]) is int and ticket[k]>=0 for k in ("version","refund")),"projection schema: ticket")
def physical_window(rows,k,orig):
    residents={k.host,k.artist,k.guest};target=(k.city,k.district)
    position=dict(orig);begin=k.start;end=begin+k.duration
    debits=[];credits=[];observed_cash=[]
    def delta(t,seq,actor,fx,cause):
        what=fx["type"]
        if what=="cash":
            v=fx["amount"];demand(type(v) is int,"cash unit")
            observed_cash.append((seq,actor,v));demand(cause in {OPERATE,SETTLE},"unattributed cash in window")
            (debits if v<0 else credits).append((actor,v))
        elif actor not in residents:return
        elif what in {"move_city","move_to"}:
            arrival=(fx.get("city",position[actor][0]),fx["district"])
            if t<begin:
                # In this appointed local experiment there is no transport receipt.
                # Even an instant move away and back cannot prove non-teleportation.
                demand(arrival==position[actor],"unverified travel before appointment")
            position[actor]=arrival
        elif what not in {"stat","relation","couple","parent","remember","life"}:
            raise Mismatch("unsupported effect in physical/cash window: "+what)
        if actor in residents and begin<=t<end:demand(position[actor]==target,"place during appointment")
    crossed=False
    for seq,t,kind,subject,raw in sorted(rows,key=lambda r:(r[1],r[0])):
        if t>end:break
        if t>=begin and not crossed:
            demand(all(position.get(a)==target for a in residents),"place at appointment start");crossed=True
        e=json.loads(raw)
        if kind=="action_resolved":
            cursor=t
            for action in e["actions"]:
                m=action["minutes"];demand(type(m) is int and m>=0,"unsupported action time")
                if subject in residents and e.get("intent")!="Концерт" and m>0:
                    demand(not (cursor<end and begin<cursor+m),"overlapping physical occupancy")
                for a,fx in action["effects"]:delta(t,seq,a,fx,None)
                cursor+=m
        elif kind=="effects":
            for a,fx in e["effects"]:delta(t,seq,a,fx,e.get("cause"))
        elif kind=="born":
            if e["id"] in residents:
                home=(e.get("city") or "kyiv",e["district"])
                demand(home==orig.get(e["id"]),"birth place/observed origin mismatch")
        elif kind=="god":
            demand(not e.get("ops") and not e.get("targets"),"unattributed God changes in cash/place window")
        elif kind=="status_lost":
            if subject in residents:
                arrival=(e["city"],e["district"])
                if t<begin:demand(position[subject]==arrival,"unverified travel before appointment")
                position[subject]=arrival
                if begin<=t<end:demand(position[subject]==target,"place during appointment")
        elif kind not in {"world_created","portrait","reflected"}:
            raise Mismatch("unsupported event in physical/cash window: "+kind)
    demand(crossed,"missing physical window")
    demand(debits==[(k.guest,-k.price)],"single debit in full cash window")
    demand(Counter(credits)==Counter([(k.artist,k.price//2),(k.host,k.price-k.price//2)]),"settlement in full cash window")
    return observed_cash


def observe(rows, appointment, published, guest_view, distant_view, origin_people):
    """Scope: exactly one controlled concert at known terms; not a generic world decoder.
    All effects are reconstructed from the R6 journal and role-specific projections.
    No conclusions about rides/doors/internet globally follow from this test."""
    k=appointment
    demand(len({k.host,k.artist,k.guest,k.distant})==4,"actors")
    demand(all(type(x) is int and x>0 for x in (k.host,k.artist,k.guest,k.distant,k.price,k.duration,k.start)),"terms")
    demand(rows and len({r[0] for r in rows})==len(rows) and all(a[0]<b[0] for a,b in zip(rows,rows[1:])), "journal sequence")
    for role,part in zip(("host","guest","distant"),(published,guest_view,distant_view)):
        verify_projection(part,role)
    public_fields=PUBLIC-{"own","invited_by"}
    for projection in [guest_view,distant_view]:
        demand(all(f in published and f in projection and type(published[f]) is type(projection[f]) and published[f]==projection[f] for f in public_fields),"view mismatch")
    demand(type(published["capacity"]) is int and type(published["sold"]) is int and type(published["attended"]) is int,"capacity")
    demand(published["host"]==k.host and published["artist"]==k.artist and published["id"]==1,"service identity")
    own=guest_view["own"]; remote=distant_view["own"]
    demand(published["phase"]=="finished" and published["capacity"]==1 and published["sold"]==1 and published["attended"]==1,"capacity")
    demand(published["price_minor"]==k.price and published["start"]==k.start and published["minutes"]==k.duration and (published["city"],published["district"])==(k.city,k.district),"terms")
    demand(own and own["seat"]=="attended" and own["refund"]==0 and remote is None,"ownership")
    demand(published["own"] is None and published["reserve_minor"]==0 and published["income_minor"]==k.price-k.price//2,"organizer balance")
    demand(all(p["invited_by"] is None and p["work"] is None and p["confirmed"] is True and p["service"]=="Eventbrite" for p in (published,guest_view,distant_view)),"unexpected published terms")
    local=(k.city,k.district)
    demand(all(origin_people.get(a)==local for a in (k.host,k.artist,k.guest)) and origin_people.get(k.distant) is not None and origin_people[k.distant]!=local,"location")
    debits=[];credits=[];visits=[];seqs=[]
    for seq,t,kind,subject,raw in rows:
        e=json.loads(raw);demand(kind==e.get("type"),"event type")
        if kind=="effects" and e.get("cause") in {"Операция афиши","Расчёт концерта","Концерт отменён"}:
            demand(e.get("id")==subject,"effect owner")
            for owner,delta in e["effects"]:
                if delta.get("type")!="cash":continue
                amount=delta["amount"];demand(type(amount) is int and type(owner) is int,"money unit")
                if amount<0:debits.append((owner,-amount));demand(e["cause"]=="Операция афиши" and t<k.start,"debit time")
                elif amount>0:credits.append((owner,amount));demand(e["cause"]=="Расчёт концерта" and t==k.start+k.duration,"settlement time")
                seqs.append(seq)
        if kind=="action_resolved" and e.get("intent")=="Концерт":
            demand(e["id"]==subject and t==k.start,"visit time or owner");demand(len(e["actions"])==1,"visit count")
            a=e["actions"][0];prim=a["primitive"]
            demand(a["ok"] is True and type(a["minutes"]) is int and a["minutes"]==k.duration and prim.get("kind")=="spend_time" and prim.get("activity")=="socialize" and prim.get("minutes")==k.duration,"visit duration")
            demand(a.get("price") is None and not any(d.get("type")=="cash" for _,d in a["effects"]), "visit charged again")
            demand(any(owner==subject and d.get("type")=="stat" and d.get("stat")==("skill" if subject==k.artist else "mood") and d.get("d",0)>0 for owner,d in a["effects"]),"visit has no effect")
            visits.append(subject);seqs.append(seq)
    demand(debits==[(k.guest,k.price)],"single debit")
    demand(Counter(credits)==Counter([(k.artist,k.price//2),(k.host,k.price-k.price//2)]),"settlement")
    demand(Counter(visits)==Counter([k.guest,k.host,k.artist]),"visit ownership")
    window_cash=physical_window(rows,k,origin_people)
    return {"window_cash_entries":len(window_cash),"capacity":1,"ticket_debits":len(debits),"paid_minor":sum(v for _,v in debits),"net_minor":sum(v for _,v in credits)-sum(v for _,v in debits),"attended":1,"minutes_each":k.duration,"locality_precision":"district (not a street address or route)","selected_event_refs":sorted(set(seqs))}

