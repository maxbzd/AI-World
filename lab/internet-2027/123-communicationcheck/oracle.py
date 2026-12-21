"""Independent expectations. Input is a captured experiment, never a source of game events."""
from itertools import groupby

ROLES = ("host", "attendee", "declined", "late", "removed")
def evaluate(plan, obs):
    fail = []
    def require(ok, name):
        if not ok: fail.append(name)
    if set(plan["roles"]) != set(ROLES): raise ValueError("invalid roles")
    h,a,d,l,r = (plan["roles"][n] for n in ROLES)
    if len({h,a,d,l,r})!=5: raise ValueError("role identities must be distinct")
    begin,delay,length=plan["start"],plan["delay"],plan["duration"]
    if not 0<delay<length: raise ValueError("invalid intervals")
    ids={h,a,d,l,r}
    # Rights distinguish durable delivery from visibility now. The late participant
    # never gains retrospective access, the removed participant loses old AND new text.
    policy={"private_before":{h,a,r},"private_after_old":{h,a},
            "private_after_new":{h,a,l},"agenda_after":{h,a,d,l},
            "transcript_after":{h}}
    require(set(obs["matrix"])==set(policy),"visibility: coverage")
    for k,allowed in policy.items():
        actual=obs["matrix"].get(k,{})
        require(set(actual)=={str(i) for i in ids} and
                all(type(actual[str(i)]) is bool and actual[str(i)]==(i in allowed) for i in ids),
                "visibility: "+k)
    want=[(a, True),(d,False),(l,True),(r,True)]
    entries=obs["chat_replies"]
    require(len(entries)==4 and {q["recipient"] for q in entries}==ids-{h}, "recipient: coverage")
    require(all(type(q["accepted"]) is bool and type(q["recipient"]) is int and type(q["actor"]) is int for q in entries), "recipient: typed decisions")
    require(sorted((q["recipient"],q["accepted"]) for q in entries)==sorted(want) and
            all(q["actor"]==q["recipient"] for q in entries),"recipient: consent")
    # Both types live in the same events sequence. Each action needs its own
    # positive native row; a reply cannot also serve as an invitation.
    refs=[q.get(k) for q in entries for k in ("invitation_ref","reply_ref")]
    require(len(refs)==8 and all(type(ref) is int and ref>0 for ref in refs)
            and len(set(refs))==len(refs)
            and all(q["reply_ref"]>q["invitation_ref"] for q in entries),
            "source: reply lineage")
    control=plan["busy_control"]["intervals"]
    if any(type(x[k]) is not int for x in control for k in ("actor","at","seq","minutes")) or any(x["minutes"]<=0 or x["seq"]<=0 for x in control):
        raise ValueError("invalid stock interval")
    def free(who,t):
        return not any(x["actor"]==who and x["at"]<=t<x["at"]+x["minutes"] for x in control)
    intervals={h:[],a:[],l:[]}
    for t in range(begin,begin+length):
        guests=[i for i,arrival in [(a,begin),(l,begin+delay)] if t>=arrival and free(i,t)]
        if free(h,t) and guests:
            for i in [h,*guests]:intervals[i].append(t)
    expected_slices=[]
    for who,minutes in intervals.items():
        for _,group in groupby(enumerate(minutes),key=lambda v:v[1]-v[0]):
            chunk=[t for _,t in group];expected_slices.append((who,chunk[0],len(chunk)))
    expected_slices.sort()
    slices=obs["debits"]
    require(all(type(s[k]) is int for s in slices for k in ("actor","at","minutes","seq"))
            and sorted((s["actor"],s["at"],s["minutes"]) for s in slices)==expected_slices,
            "time: world spans")
    require(len({s["seq"] for s in slices})==len(slices) and all(s["seq"]>0 for s in slices),"source: repeated debit")
    refs=obs["room_refs"]
    require(set(refs)=={str(i) for i in ids} and
            all(sorted(s["seq"] for s in slices if s["actor"]==i)==sorted(refs[str(i)]) for i in ids),
            "source: room-to-journal refs")
    expected_cost={str(i):sum(n for who,_,n in expected_slices if who==i) for i in ids}
    expected_cost[str(r)]=None  # absent projection != measured zero; underlying journal above must have no debit.
    require(obs["room_minutes"]==expected_cost,"time: actor totals")
    return fail

def mutations(plan,obs):
    import copy
    variants={}
    for name in ("recipient","time","visibility","duplicate","missing-role"):
        row=copy.deepcopy(obs);h,a,d,l,r=(plan["roles"][k] for k in ROLES)
        if name=="recipient":row["chat_replies"][0]["recipient"]=d
        if name=="time":row["debits"][0]["at"]+=1
        if name=="visibility":row["matrix"]["private_after_old"][str(r)]=True
        if name=="duplicate":row["debits"].append(row["debits"][0])
        if name=="missing-role":row["matrix"]["private_after_new"].pop(str(l))
        variants[name]=evaluate(plan,row)
    return variants

