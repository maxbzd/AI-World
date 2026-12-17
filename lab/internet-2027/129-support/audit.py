#!/usr/bin/env python3
"""Independent accounting check for the exact controlled scenario, not a production codec."""
import copy,json,sys
from statistics import median

def check(r):
    a,b,c,d = r["actors"]
    assert len(set(r["actors"]))==4
    assert r["off_and_aa"] and r["insufficient"]=="insufficient funds"
    assert r["end"]-r["start"]==28*1440
    events=r["actions"]
    assert len(events)==16
    ids=[e["seq"] for e in events]
    assert ids==sorted(set(ids))
    assert ids[:10]==list(range(r["initial_events"]+1,r["initial_events"]+11))
    sub,pat,open_note=ids[:3]
    assert r["archive_at_end"]==[open_note]
    expected=[("open",a,None),("open",a,None)]+[("promise",a,sub)]*3
    expected+= [("join",who,sub) for who in (b,c,d)]+[("publish",a,sub)]*2
    expected+= [("upgrade",c,sub),("cancel",d,sub),("publish",a,sub),("refund",a,sub),
                ("tip",b,pat),("refund",a,pat)]
    assert [(e["kind"],e["actor"],e["channel"]) for e in events]==expected
    assert [e["at"]-r["start"] for e in events]==[0]*10+[14*1440]*6
    assert r["world_id"].startswith("local129-")
    assert r["refs"]==[[seq,{6:ids[3],7:ids[4],10:ids[4]}.get(i),"c"+str(seq-1)] for i,seq in enumerate(ids)]
    assert [x["stage"] for x in r["checkpoints"]]==["start","upgrade","end"]
    low,mid,high=ids[2:5]
    for j,x in enumerate(r["checkpoints"]):
        assert x["minute"]==r["start"]+j*14*1440
        assert [(i["issue"],i["tier"],i["due_minute"]-r["start"]) for i in x["calendar"]]==[
            (low,"free",2*1440),(mid,"member",7*1440),(high,"patron",21*1440)]
        assert [i["status"] for i in x["calendar"]]==["published","published","published" if j else "scheduled"]
        assert x["owed"]=={str(ids[5]):[],str(ids[6]):[],str(ids[7]):[] if j else [high]}
        levels=[low] if j==2 else [low,mid,high] if j else [low,mid]
        assert x["visible"]==[[[low],[]],[[low],[low]],[levels,levels],[levels,levels]]
        for n,m in enumerate(x["membership"]):
            if j==2 and n==1:
                assert m is None
                continue
            assert m["period"]==ids[5+n] and m["until"]==r["start"]+28*1440 and m["active"]==(j!=2)
            assert m["tier"]==["free","patron" if j else "member","patron"][n]
            assert m["next"]==(None if n==2 and j else m["tier"])
            assert m["promised"]==[[],[mid,high] if j else [mid],[high]][n]
    delta=(304-101+1)//2
    assert r["price_remaining"]==delta and r["price_full"]==304
    items=[(6,c,a,101,6),(7,d,a,304,7),(10,c,a,delta,6),(13,a,c,101+delta,6),
           (14,b,a,17,14),(15,a,b,17,14)]
    posts=r["postings"]
    assert len(posts)==len(items)
    charges=[0]*16
    for p,(index,src,dst,amount,ref) in zip(posts,items):
        charges[index]=amount
        assert p=={"transaction_id":ids[index],"payer":src,"recipient":dst,"fee_minor":0,
            "amount_minor":amount,"basis_ref":ids[ref],"currency":"UAH"}
    assert [e["quote"] for e in events]==charges
    for (before,after),subset in zip([r["wallets"][:2],r["wallets"][2:]],[posts[:2],posts[2:]]):
        expected=before.copy()
        for p in subset:
            expected[str(p["payer"])]-=p["amount_minor"]
            expected[str(p["recipient"])]+=p["amount_minor"]
        assert expected==after and sum(before.values())==sum(after.values())

def inject(r):
    mutations=[
        lambda x:x["postings"].append(x["postings"][0]),
        lambda x:x["postings"][0].update(payer=x["actors"][1]),
        lambda x:x["postings"][1].update(currency="USD"),
        lambda x:x["postings"][2].update(amount_minor=304),
        lambda x:x["postings"][3].update(basis_ref=x["actions"][7]["seq"]),
        lambda x:x["postings"][4].update(fee_minor=1),
        lambda x:x["postings"][5].update(transaction_id=0),
        lambda x:x["actions"][10].update(at=x["start"]),
        lambda x:x["actions"][11].update(kind="renew"),
        lambda x:x["actions"][12].update(channel=x["actions"][1]["seq"]),
        lambda x:x["wallets"][-1].update({str(x["actors"][1]):-1}),
        lambda x:x.update(archive_at_end=x["archive_at_end"]+[x["actions"][3]["seq"]]),
        lambda x:x["checkpoints"][0]["membership"][1].update(until=1),
        lambda x:x["checkpoints"][1]["visible"][1][1].append(x["actions"][4]["seq"]),
        lambda x:x["checkpoints"][2]["calendar"][2].update(status="scheduled"),
        lambda x:x["checkpoints"][0].update(owed={}),
        lambda x:x["refs"][10].__setitem__(1,x["actions"][3]["seq"]),
        lambda x:x.update(end=x["end"]+1),
        lambda x:x.update(insufficient="applied"),
    ]
    for n,f in enumerate(mutations):
        x=copy.deepcopy(r);f(x)
        try:check(x)
        except AssertionError:continue
        raise ValueError(f"mutation {n} accepted")
    return len(mutations)

def summarize(path):
    rows=[json.loads(x) for x in open(path,encoding="utf8") if x.strip()]
    if not __debug__:raise RuntimeError("Need assertions")
    assert [r["seed"] for r in rows] in ([129001],list(range(129011,129019)))
    for r in rows:check(r)
    bad=sum(inject(r) for r in rows)
    print("worlds",len(rows),"mutations rejected",bad)
    print("base_events",sum(x["baseline_records"] for x in rows),"same_ordinary",sum(x["ordinary_match"] for x in rows))
    for q in ["base_activity","active_activity"]:
        print(q,{k:sum(x[q][k] for x in rows) for k in rows[0][q]})
    for k in ["base","aa","off","on"]:
        print(k,"median two 14-day invocations (ms), median peak (KiB), median bytes",
              median(sum(x["timings"][k+s]["ms"] for s in ["","2"]) for x in rows),
              median(max(x["timings"][k+s]["rss_kib"] for s in ["","2"]) for x in rows),
              median(x["bytes"][k] for x in rows))
    print("postings",sum(len(x["postings"]) for x in rows),"net per world",sum(p["amount_minor"]*(1 if p["recipient"]==rows[0]["actors"][0] else -1) for p in rows[0]["postings"]))

if __name__=="__main__":
    for path in sys.argv[1:]:summarize(path)
    if len(sys.argv)==1:sys.exit("audit.py FILE.jsonl ...")
