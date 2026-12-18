"""Sensitivity on disposable copies of *real* sealed game exports, never on originals.
Supply the directory produced by joint.py --mixed. Read-only baselines and per-row
damage attribution. The one-unit fault is injected into an independent closing
observation, not misrepresented as a defect observed in an undamaged game.
"""
from collections import Counter
import argparse, copy, hashlib, json, sqlite3, sys, tempfile, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"scripts"))
from tradecheck import inspect, journal_row


def connect(p):
    return sqlite3.connect(p.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)


def digest(db):
    h=hashlib.sha256()
    with connect(db) as c:
        for row in c.execute("select seq,t,kind,subject,payload from events order by seq"):
            h.update(journal_row(row))
        return h.hexdigest(),int(c.execute("select value from meta where key='now'").fetchone()[0])


def naive(db):
    # Deliberately weak comparison, not a payment validator.
    with connect(db) as c:
        return sum(sum(json.loads(raw)["record"]["movement"].values())
                   for raw, in c.execute("select payload from events where kind='payment'"))


def role_totals(db):
    # Stronger control: aggregate actual journal legs per named payer/till/hold,
    # then compare closing deltas with the unaltered run. Still blind to timing
    # and ownership of goods. Deliberately confined to the #142 mutation set.
    totals=Counter()
    with connect(db) as c:
        for raw, in c.execute("select payload from events where kind='payment'"):
            r=json.loads(raw)["record"]; t=r["command"]["terms"];v=r["movement"]
            for who,amount in [(next(iter(t["payer"].items())),v["payer"]),
                               (next(iter(t["recipient"].items())),v["recipient"]),
                               (("business",t["service"]),v["service"]),(("hold",r["transaction_id"]),v["held_minor"])]:
                totals[who]+=amount
    return {k:v for k,v in totals.items() if v}

def run_case(p,damage):
    bundle=json.loads(p.with_suffix(".json").read_text());case=bundle["case"]; mix=bundle["mixed"]
    target=p; directory=tempfile.TemporaryDirectory()
    try:
        if damage:
            target=Path(directory.name)/"damaged.db"
            with connect(p) as src,sqlite3.connect(target) as dest: src.backup(dest)
            with sqlite3.connect(target) as c:
                rows=list(c.execute("select seq,t,payload from events where kind='payment' order by seq"))
                refunded=[(s,t,json.loads(raw)) for s,t,raw in rows
                          if json.loads(raw)["record"]["status"] in ("refunded","partially_refunded")]
                if len(refunded)!=1: raise ValueError("requires exactly one actual refund")
                s,t,f=refunded[0]
                if "double" in damage:
                    dup=copy.deepcopy(f);r=dup["record"];highest=c.execute("select max(seq) from events").fetchone()[0]
                    r["command"].update(expected_revision=highest,expected_minute=mix["through"],request_id="distinct-repeat147")
                    r["source_refs"]=[s]
                    c.execute("insert into events(seq,t,kind,subject,payload) values(?,?,'payment',NULL,?)",
                            (highest+1,mix["through"],json.dumps(dup)))
                if "paired" in damage:
                    ps,_,raw=next(row for row in rows if json.loads(row[2])["record"]["status"]=="settled")
                    opening=json.loads(raw);opening["record"]["movement"]["recipient"]-=1
                    opening["record"]["movement"]["service"]+=1
                    c.execute("update events set payload=? where seq=?",(json.dumps(opening),ps))
                if "round" in damage or "paired" in damage:
                    # In the partial route use the actual round-half-up fee instead
                    # of the specified cumulative floor. The full route is a
                    # separate one-minor fee drift control, NOT a fractional tie.
                    rr=f["record"];tm=rr["command"]["terms"]
                    if rr["status"]=="partially_refunded":
                        num=rr["refunded_minor"]*tm["fee_minor"];den=tm["amount_minor"]
                        if (2*num+den)//(2*den)-num//den!=1:
                            raise ValueError("selected native fraction has no rounding distinction")
                    f["record"]["movement"]["recipient"]+=1
                    f["record"]["movement"]["service"]-=1
                    c.execute("update events set payload=? where seq=?",(json.dumps(f),s))
                if "absolute" in damage:
                    w=next(w for w in reversed(mix["windows"]) if w["accepted"] and w["after_stock"]>0)
                    for k in ("before_stock","after_stock","before_units","after_units"): w[k]-=1
                if "tail" in damage:
                    last=max(w["end_seq"] for w in mix["windows"])
                    out=c.execute("delete from events where seq>?",(last,))
                    if not out.rowcount: raise ValueError("this seed must have a tail after the final window")
                if "rewrite" in damage:
                    rs,raw=c.execute("select seq,payload from events where kind='reflected' order by seq desc limit 1").fetchone()
                    v=json.loads(raw); v["thought"]+=" [synthetic one-row evidence mismatch]"
                    c.execute("update events set payload=? where seq=?",(json.dumps(v),rs))
                if "clock" in damage:
                    c.execute("update meta set value=? where key='now'",(str(mix["through"]-1),))
                if "unit" in damage:
                    w=next((w for w in mix["windows"] if w["accepted"]),None)
                    if w is None: raise ValueError("no observed native acquisition")
                    # Remove the actual newly-acquired durable item, not an expired one.
                    idx=next(i for i,x in enumerate(w["after_inventory"]) if x["category"]==w["category"]
                        and x["bought_at"]==w["minute"] and x["tier"]=="standard" and x["valid_days"]==0)
                    del w["after_inventory"][idx]; w["after_items"]-=1
        t=time.perf_counter_ns();r=inspect(target,case,mix);ms=round((time.perf_counter_ns()-t)/1e6,3)
        reasons=[v["code"] for v in r["failures"]]
        expected={k for flag,k in [("double","duplicate_or_excess_refund"),("unit","missing_unit"),("round","payment_leg_or_rounding")] if flag in damage}
        if "paired" in damage: expected.add("payment_leg_or_rounding")
        if "absolute" in damage: expected.add("absolute_stock_at_window")
        if "clock" in damage: expected.add("native_clock_mismatch")
        if {"double","tail"}.intersection(damage): expected.add("final_revision_mismatch")
        if {"double","round","paired","tail","rewrite"}.intersection(damage): expected.add("journal_fingerprint_mismatch")
        if set(reasons)!=expected or len(reasons)!=len(expected)+int("paired" in damage) or r["gaps"]:
            raise ValueError((p.name, sorted(damage),r["failures"],r["gaps"]))
        return {"reasons":r["failures"],"total_only_minor":naive(target),
                "role_totals_differ":role_totals(target)!=role_totals(p),"ms":ms,"edges":len(r["transfer_edges"]),"rows":r["rows"]}
    finally: directory.cleanup()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("evidence",type=Path)
    p.add_argument("--stock",type=Path);p.add_argument("--seeds",type=int,required=True,nargs="+")
    a=p.parse_args(); out=[]
    for seed in a.seeds:
        item={"seed":seed}; cases={}
        for mode in ("cancel","partial","exchange","appeal"):
            db=a.evidence/f"{seed}-{mode}.db"; case=json.loads(db.with_suffix(".json").read_text())["case"]
            r=inspect(db,case)
            if r["failures"] or r["gaps"] or not r["transfer_edges"]: raise ValueError((mode,r))
            cases[mode]={k:case[k] for k in ("order","payment","before","after","placed","received","remaining","quarantined")}
        mixed=a.evidence/f"{seed}-mixed.db"; before=digest(mixed)
        fault={}
        for flags in ((),("double",),("unit",),("round",),("paired",),("double","unit","round")):
            fault["+".join(flags) or "undamaged"]=run_case(mixed,flags)
        evidence_binding={tag:run_case(mixed,(tag,)) for tag in ("absolute","tail","rewrite","clock")}
        if before!=digest(mixed) or before[1]!=180*1440: raise ValueError("unexpected source change or duration")
        obs=json.loads(mixed.with_suffix(".json").read_text())["mixed"];counts=Counter(w["reason"] for w in obs["windows"])
        expiries=sum(sum(i["valid_days"]!=0 and i["bought_at"]+1440*i["valid_days"]<=w["minute"]
            for i in w["before_inventory"]) for w in obs["windows"] if w["accepted"])
        item.update(outcomes=dict(counts),expired_old_items_removed=expiries,cases=cases,damage=fault,evidence_binding=evidence_binding,digest=before[0],duration_minutes=before[1])
        if a.stock:
            x=a.stock/f"{seed}-A.db"; y=a.stock/f"{seed}-AA.db";h,now=digest(x);r=inspect(x)
            if (h,now)!=digest(y) or now!=180*1440 or r["transfer_edges"] or r["failures"]:
                raise ValueError("stock repeat not identical")
            item["stock"]={"rows":r["rows"],"journal_sha256":h,"legacy_not_receipts":r["legacy_modelled_not_receipts"],
                           "settlements":len(r["transfer_edges"])}
        out.append(item)
    print(json.dumps(out,sort_keys=True,indent=2))
if __name__=="__main__":main()
