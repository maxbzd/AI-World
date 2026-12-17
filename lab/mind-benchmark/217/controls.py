"""Independent fixture oracles: a passed contract does not implement a missing game feature."""
def review_shift(slot, workers, receipts):
    if len(workers)!=1 or len(set(workers))!=1:raise ValueError("one slot: one worker")
    if len(receipts)!=1:raise ValueError("expected exactly one matched wage, not a wallet total")
    e=receipts[0]
    if e!=dict(slot=slot,payer=10,worker=workers[0],credited=12500,debited=-12500):raise ValueError("unmatched sides")
def review_duet(minutes, rights, shares):
    if set(minutes)!={1,4} or min(minutes.values())<=0:raise ValueError("both contributed")
    if set(rights)!=set(minutes) or any(type(v)!=bool for v in rights.values()):raise ValueError("missing declared rights")
    if set(shares)!=set(minutes) or any(type(v)!=int or not (0<=v<=10000) for v in shares.values()) or sum(shares.values())!=10000:raise ValueError("share sum")
def cancel(advance,delivered,notice,refund,change_client,change_artist):
    if type(advance)!=int or advance<=0 or delivered or notice is not True:raise ValueError("no notified non-delivery")
    if (advance,refund,change_client,change_artist)!=(advance,advance,0,0):raise ValueError("incomplete cancellation")
def control_pack():
    return {"one_shift":{"slot":"sep-17-A","applicants":[2,7],"workers":[7],"receipts":[{"slot":"sep-17-A","payer":10,"worker":7,"credited":12500,"debited":-12500}]},
            "duet_rights":{"minutes":{"1":60,"4":90},"remix_rights":{"1":False,"4":True},"shares_basis_points":{"1":4000,"4":6000}},
            "delayed_subscription":{"advance_minor":25000,"delivered":False,"notice":True,"refund_minor":25000,"wallet_net_minor":[0,0]},
            "provenance":"fixture contracts only; not core events, rights, scheduler, or payment guarantees"}
def validate_control_pack(p):
    s=p["one_shift"];w=s["workers"];r=s["receipts"]
    if set(s['applicants'])!={2,7} or not set(w)<=set(s['applicants']):raise ValueError("unknown candidate")
    review_shift(s["slot"],w,r)
    d=p["duet_rights"];review_duet(*[{int(k):v for k,v in d[n].items()} for n in ('minutes','remix_rights','shares_basis_points')])
    c=p["delayed_subscription"];cancel(c["advance_minor"],c["delivered"],c["notice"],c["refund_minor"],*c["wallet_net_minor"])

