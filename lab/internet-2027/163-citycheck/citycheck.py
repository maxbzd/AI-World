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

def observe(rows, appointment, published, guest_view, distant_view, origin_people):
    """Scope: exactly one controlled concert at known terms; not a generic world decoder.
    All effects are reconstructed from the R6 journal and role-specific projections.
    No conclusions about rides/doors/internet globally follow from this test."""
    k=appointment
    demand(len({k.host,k.artist,k.guest,k.distant})==4,"actors")
    demand(all(type(x) is int and x>0 for x in (k.host,k.artist,k.guest,k.distant,k.price,k.duration,k.start)),"terms")
    demand(rows and len({r[0] for r in rows})==len(rows) and all(a[0]<b[0] for a,b in zip(rows,rows[1:])), "journal sequence")
    public_fields=("id","city","district","host","artist","start","minutes","price_minor","capacity","attended","sold","phase")
    for projection in [guest_view,distant_view]:
        demand(all(f in published and f in projection and type(published[f]) is type(projection[f]) and published[f]==projection[f] for f in public_fields),"view mismatch")
    demand(type(published["capacity"]) is int and type(published["sold"]) is int and type(published["attended"]) is int,"capacity")
    demand(published["host"]==k.host and published["artist"]==k.artist and published["id"]==1,"service identity")
    own=guest_view["own"]; remote=distant_view["own"]
    demand(published["phase"]=="finished" and published["capacity"]==1 and published["sold"]==1 and published["attended"]==1,"capacity")
    demand(published["price_minor"]==k.price and published["start"]==k.start and published["minutes"]==k.duration and (published["city"],published["district"])==(k.city,k.district),"terms")
    demand(own and own["seat"]=="attended" and own["refund"]==0 and remote is None,"ownership")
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
    return {"capacity":1,"ticket_debits":len(debits),"paid_minor":sum(v for _,v in debits),"net_minor":sum(v for _,v in credits)-sum(v for _,v in debits),"attended":1,"minutes_each":k.duration,"locality_precision":"district (not a street address or route)","selected_event_refs":sorted(set(seqs))}

