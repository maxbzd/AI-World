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
    demand(k.price>0 and k.duration>0,"terms")
    demand(rows and len({r[0] for r in rows})==len(rows) and all(a[0]<b[0] for a,b in zip(rows,rows[1:])), "journal sequence")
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
                if amount<0:debits.append((owner,-amount));demand(t<k.start,"debit time")
                elif amount>0:credits.append((owner,amount));demand(t==k.start+k.duration,"settlement time")
                seqs.append(seq)
        if kind=="action_resolved" and e.get("intent")=="Концерт":
            demand(e["id"]==subject and t==k.start,"visit time or owner");demand(len(e["actions"])==1,"visit count")
            a=e["actions"][0];prim=a["primitive"]
            demand(a["ok"] is True and type(a["minutes"]) is int and a["minutes"]==k.duration and prim.get("kind")=="spend_time" and prim.get("activity")=="socialize" and prim.get("minutes")==k.duration,"visit duration")
            visits.append(subject);seqs.append(seq)
    demand(debits==[(k.guest,k.price)],"single debit")
    demand(Counter(credits)==Counter([(k.artist,k.price//2),(k.host,k.price-k.price//2)]),"settlement")
    demand(Counter(visits)==Counter([k.guest,k.host,k.artist]),"visit ownership")
    return {"capacity":1,"ticket_debits":len(debits),"paid_minor":sum(v for _,v in debits),"net_minor":sum(v for _,v in credits)-sum(v for _,v in debits),"attended":1,"minutes_each":k.duration,"locality_precision":"district (not a street address or route)","selected_event_refs":sorted(set(seqs))}

