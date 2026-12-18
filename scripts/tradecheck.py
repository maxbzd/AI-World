#!/usr/bin/env python3
"""Owner-only offline audit of a *paused copy* of a fictional R6 world.
No database writes, external network calls, rates, or inferred payments.
Exit 0: scoped evidence reconciles; 1: mismatch; 2: insufficient/input error.
"""
import argparse
import hashlib
from collections import Counter
import json
from pathlib import Path
import sqlite3
import sys


class Fault(ValueError):
    pass


def require(test, code):
    if not test:
        raise Fault(code)


def number(n, lo=0):
    require(type(n) is int and lo <= n <= 2**53-1, "invalid_integer")
    return n


def account(x):
    require(isinstance(x, dict) and len(x) == 1, "invalid_account")
    k, n = next(iter(x.items()))
    require(k in ("resident", "business"), "invalid_account")
    return k + ":" + str(number(n, 1))


def typed(v):
    if isinstance(v, str):
        return v, {}
    require(isinstance(v, dict) and len(v) == 1, "invalid_operation")
    return next(iter(v.items()))


def object_pairs(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result, "duplicate_json_key")
        result[k] = v
    return result


def journal_row(row):
    """Version-2 fingerprint: UTF-8 compact JSON array per original SQLite row."""
    return json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf-8")+b"\n"


def unpack(s):
    return json.loads(s, object_pairs_hook=object_pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(Fault("nonfinite")))


class Audit:
    def __init__(self):
        self.seq = 0
        self.seed = None
        self.world = None
        self.latest = {}
        self.count = Counter()
        self.failures = []
        self.gaps = set()
        self.seen = set()
        self.basis = {}
        self.tx = {}
        self.orders = {}
        self.lots = {}
        self.goods = Counter()
        self.funds = Counter()
        self.edges = []
        self.legacy = Counter()
        self.sales_this_month = Counter()
        self.monthly = []
        self.ordinary_purchases = Counter()
        self.subs = {}
        self.offers = {}
        self.min_t = self.max_t = None
        self.store_sales = {}
        self.born = set()

    def fault(self, code, ref=None):
        self.failures.append({"seq": self.seq if ref is None else ref, "code": code})

    def verify(self, yes, code):
        if not yes:
            self.fault(code)

    def edge(self, ref, debit, credit, amount):
        if amount:
            require(amount > 0 and debit != credit, "invalid_edge")
            self.funds[debit] -= amount
            self.funds[credit] += amount
            self.edges.append([self.seq, ref, debit, credit, amount])

    def payment(self, rec, c):
        seq = self.seq
        t = c["terms"]
        b = t["basis_ref"]
        require(b["world_id"] == self.world and t["currency"] == "UAH", "scope_currency")
        key = (b["kind"], number(b["id"], 1))
        number(b["version"], 1)
        gross, fee = number(t["amount_minor"], 1), number(t["fee_minor"])
        payer, seller = account(t["payer"]), account(t["recipient"])
        service = account({"business": t["service"]})
        require(len({payer, seller, service}) == 3 and fee < gross, "invalid_terms")
        op, detail = typed(c["kind"])
        tx = number(rec["transaction_id"], 1)
        if op != "refund" and "resident" in t["payer"]:
            require(c["actor"]==t["payer"]["resident"],"wrong_payment_actor")
        if op == "refund" and "resident" in t["recipient"]:
            require(c["actor"]==t["recipient"]["resident"],"wrong_refund_actor")
        held = f"hold:{tx}"
        before = 0
        order = self.orders.get(key[1]) if key[0] == "order" else None
        if order:
            q = order["quote"]
            if op=="refund":
                require(q["owner"]==c["actor"],"wrong_refund_actor")
            require(q["buyer"] == t["payer"].get("resident") and q["seller"] == t["recipient"].get("business")
                    and q["total_minor"] == gross, "quote_payment_mismatch")
        else:
            self.gaps.add("no native checkout counterpart for one or more payments")
        if op in ("pay", "hold"):
            require(tx == seq and key not in self.basis and tx not in self.tx, "duplicate_basis")
            refs = []
            state = "held" if op == "hold" else "settled"
            movement = [-gross, 0, 0, gross] if op == "hold" else [-gross, gross-fee, fee, 0]
        else:
            require(op in ("capture", "cancel", "refund"), "unknown_payment_operation")
            require(number(detail["transaction_id"], 1) == tx and self.basis.get(key) == tx, "transaction_link")
            old = self.tx[tx]
            require(t == old["terms"], "changed_terms")
            refs = [old["last"]]
            before = old["refunded"]
            if op == "refund":
                total = number(detail["total_minor"], 1)
                require(old["state"] in ("settled", "partially_refunded") and before < total <= gross,
                        "duplicate_or_excess_refund")
                delta = total-before
                # Independent exact rational split. Allocate *cumulative* fees,
                # not round-to-nearest and not the floor of each instalment.
                returned = divmod(total*fee, gross)[0] - divmod(before*fee, gross)[0]
                state = "refunded" if total == gross else "partially_refunded"
                movement = [delta, -(delta-returned), -returned, 0]
                before = total
            else:
                require(old["state"] == "held", "hold_not_open")
                state = "settled" if op == "capture" else "cancelled"
                movement = [0, gross-fee, fee, -gross] if op == "capture" else [gross, 0, 0, -gross]
        actual = rec["movement"]
        expected = dict(zip(("payer","recipient","service","held_minor"),movement))
        self.verify(set(actual) == set(expected) and all(type(v) is int for v in actual.values())
                    and actual == expected, "payment_leg_or_rounding")
        self.verify(rec["status"] == state and number(rec["refunded_minor"]) == before and rec["source_refs"] == refs,
                    "payment_receipt_or_prior")
        if op == "hold":
            self.edge(tx,payer,held,gross)
        elif op == "cancel":
            self.edge(tx,held,payer,gross)
        elif op == "refund":
            self.edge(tx,seller,payer,-movement[1])
            self.edge(tx,service,payer,-movement[2])
        else:
            source = held if op == "capture" else payer
            self.edge(tx,source,seller,gross-fee)
            self.edge(tx,source,service,fee)
        self.basis[key] = tx
        self.tx[tx] = {"terms": t,"last":seq,"state":state,"refunded":before}
        if order and op in ("pay","capture"):
            require(order["status"] == "reserved", "order_settled_twice_or_cancelled")
            for item in order["quote"]["items"]:
                self.lots[item["lot_id"]]["remaining"] -= item["quantity"]
                self.verify(self.lots[item["lot_id"]]["remaining"] >= 0, "negative_stock")
            order.update(status="paid",transaction=tx)
        if order and state == "refunded":
            if order["status"] == "cancelled_parcel":
                for item in order["quote"]["items"]:
                    self.lots[item["lot_id"]]["remaining"] += item["quantity"]
            order["status"] = "refunded"

    def store(self,c):
        a = c["action"]; k = a["kind"]
        if k == "publish":
            e = a["edition"]
            self.lots[self.seq] = {"placed":number(e["units"],1),"remaining":e["units"],
                                   "quarantined":0,"owner":c["actor"],"seller":number(e["business_id"],1),
                                   "product":number(e["product_id"],1),"price":number(e["price_minor"],1)}
        elif k == "buy":
            lot=self.lots[c["target"]]; n=number(a["price_minor"],1)
            require(lot["remaining"] > 0,"store_oversold")
            require(n == lot["price"],"store_fixed_price_mismatch") if a.get("service_key") != "ebay" else None
            self.store_sales[self.seq]=(c["target"],c["actor"],lot["seller"],n)
            self.sales_this_month[lot["seller"]]+=n
            lot["remaining"] -= 1
            self.goods[(c["target"],c["actor"])] += 1
            self.edge(self.seq,account({"resident":c["actor"]}),account({"business":lot["seller"]}),n)
        elif k not in ("bid","cancel_bid","withdraw"):
            raise Fault("unknown_store_operation")

    def checkout(self,c):
        a=c["action"]
        if a["kind"]=="cancel":
            o=self.orders[a["order_id"]]
            require(o["status"]=="reserved","invalid_checkout_cancel")
            o["status"]="cancelled"
            return
        require(a["kind"]=="reserve","unknown_checkout_operation")
        q=a["quote"]; seen=set(); total=0
        require(q["world_id"]==self.world and q["buyer"]==c["actor"] and q["currency"]=="UAH"
                and 1<=len(q["items"])<=16,"invalid_quote")
        for line in q["items"]:
            n=number(line["quantity"],1); lotid=number(line["lot_id"],1); lot=self.lots[lotid]
            require(lotid not in seen and lot["product"]==line["product_id"] and lot["seller"]==q["seller"]
                    and lot["price"]==line["price_minor"],"quote_lot_mismatch")
            require(q["owner"]==lot["owner"],"quote_owner")
            seen.add(lotid); total += n*number(line["price_minor"],1)
        require(total==q["goods_minor"] and total+number(q["delivery_minor"])==q["total_minor"],"quote_total")
        self.orders[self.seq]={"quote":q,"status":"reserved","transaction":None,"parcel":None}

    def delivery(self,r,c):
        ref=c["order_id"]; o=self.orders[ref]; q=o["quote"]; tx=o["transaction"]
        require(tx is not None,"unpaid_delivery")
        previous=o["parcel"]; refs=[ref,tx]+([previous] if previous is not None else [])
        require(r["source_refs"]==refs,"parcel_link")
        if previous is None:
            m=r["manifest"]
            require(isinstance(m,dict) and m["world_id"]==self.world and m["order_id"]==ref and m["payment_ref"]==tx
                    and all(m[k]==q[k] for k in ("buyer","seller","items","currency","total_minor")), "parcel_manifest")
        else:
            require(r["manifest"] is None,"replaced_manifest")
        a=c["action"]
        require(o["status"]=="paid","duplicate_or_unpaid_handover")
        if a == "receive":
            require(c["actor"]==q["buyer"],"wrong_recipient")
            for item in q["items"]:
                self.goods[(item["lot_id"],q["buyer"])] += item["quantity"]
            o["status"]="received"
        elif a == "cancel":
            o["status"]="cancelled_parcel"
        else:
            require(a in ("pack","depart","refuse","no_access","retry"),"unknown_parcel_action")
        o["parcel"]=self.seq

    def subscription(self,r,c):
        a=c["action"]; k=a["kind"]; n=number(r["amount_minor"])
        require(r["seq"]==self.seq,"subscription_seq")
        if k=="offer":
            self.offers[self.seq]=(c["actor"],number(a["single_minor"],1),number(a["family_minor"],1))
        elif k=="start":
            self.subs[self.seq]={"buyer":c["actor"],"offer":self.offers[a["offer"]],"next":None,"due":r["through"]}
        elif k in ("next","cancel","renew"):
            s=self.subs[a["subscription"]]
            require(c["actor"]==s["buyer"] and s["due"]==a["due"],"subscription_owner_or_due")
            if k=="next":
                s["next"]=s["offer"][{"single":1,"family":2}[a["tier"]]]
                require(c["quote_minor"]==s["next"],"subscription_quote")
            elif k=="cancel":
                s["next"]=None
            else:
                require(n>0 and n==s["next"]==c["quote_minor"] and r["recipient"]==s["offer"][0]
                        and c["expected_minute"]>=s["due"] and r["through"]>c["expected_minute"],
                        "unconsented_renewal")
                self.edge(self.seq,account({"resident":c["actor"]}),account({"resident":r["recipient"]}),n)
                s.update(due=r["through"], next=None)
        else: require(k in ("invite","accept","leave"),"unknown_subscription_action")
        if k!="renew": require(n==0 and r["recipient"] is None,"trial_or_pledge_as_cash")

    def event(self,seq,minute,kind,subject,payload):
        require(type(seq) is int and seq==self.seq+1,"journal_gap")
        self.seq=seq
        require(type(minute) is int,"invalid_minute")
        self.min_t=minute if self.min_t is None else min(minute,self.min_t)
        self.max_t=minute if self.max_t is None else max(minute,self.max_t)
        p=unpack(payload)
        require(p["type"]==kind,"header_payload_mismatch")
        self.count[kind]+=1
        if seq==1: require(kind=="world_created","missing_genesis")
        if kind=="world_created":
            require(seq==1 and type(p["seed"]) is int and 0<=p["seed"]<2**64,"invalid_genesis")
            self.seed=p["seed"]
        if kind=="born": self.born.add(number(p["id"],1))
        if kind in ("work_monthly","business_monthly","creator_income"):
            self.legacy[kind]+=p[{"work_monthly":"income_minor","business_monthly":"revenue_minor","creator_income":"amount_minor"}[kind]]
        if kind=="consumption":
            for business,amount in p["purchases"]:
                self.sales_this_month[business]+=amount
                self.ordinary_purchases["named_minor"]+=amount
            self.ordinary_purchases["outside_unnamed_minor"]+=p["outside_minor"]
        elif kind in ("action_resolved","effects"):
            actions=p["actions"] if kind=="action_resolved" else [p]
            for action in actions:
                for _, delta in action["effects"]:
                    if delta["type"]=="sale":
                        self.sales_this_month[delta["business"]]+=delta["amount_minor"]
        elif kind=="business_monthly":
            bid=p["id"]; already=self.sales_this_month.pop(bid,0)
            # business::month mixes capped outside demand and named sales.
            # world::apply subtracts those already credited, not an extra transfer.
            self.monthly.append([seq,bid,p["revenue_minor"],already,
                                 p["profit_minor"]-sum(v for _,v in p["dividends"])-already])
        known_base={"world_created","born","reflected","action_resolved","payday","living_costs","effects","distress",
                    "case_decided","status_lost","consumption","business_monthly","business_closed","creator_income",
                    "died","bequest","reseeded","god","portrait","quotes","couple_month","bank_monthly","child_costs",
                    "health_monthly","work_monthly","group_monthly","estate","study_monthly","defaulted"}
        if kind not in known_base and kind not in {"payment","stores","checkout","delivery","returns","reputation","subscription_v1"}:
            self.gaps.add("unrecognized event kind: "+kind)
        if kind not in {"payment","stores","checkout","delivery","returns","reputation","subscription_v1"}: return
        r=p["record"]; c=r.get("command",r.get("request"))
        require(subject is None and (kind=="subscription_v1" or r["payload_version"]==1),"index_or_version")
        w=c["world_id"]; require(isinstance(w,str) and w and (self.world is None or w==self.world),"mixed_world")
        self.world=w
        require(type(c["actor"]) is int and c["actor"] in self.born,"unknown_actor")
        require(type(c["expected_revision"]) is int and type(c["expected_minute"]) is int,"invalid_header_integer")
        require(c["expected_revision"]==seq-1 and c["expected_minute"]==minute and minute>=self.latest.get(kind,minute),
                "stale_revision_or_time")
        self.latest[kind]=minute
        rid=(kind,c["request_id"]); require(rid not in self.seen,"duplicate_request")
        self.seen.add(rid)
        if kind=="payment": self.payment(r,c)
        elif kind=="stores": self.store(c)
        elif kind=="checkout": self.checkout(c)
        elif kind=="delivery": self.delivery(r,c)
        elif kind=="subscription_v1": self.subscription(r,c)
        elif kind=="returns":
            o=self.orders[c["order_id"]]; stage=r["stage"]
            if stage=="replaced":
                require(len(o["quote"]["items"])==1 and o["status"]=="received","exchange_without_goods")
                lot=self.lots[o["quote"]["items"][0]["lot_id"]]
                require(lot["remaining"]>0 and not o.get("replaced"),"duplicate_or_unstocked_exchange")
                lot["remaining"]-=1; lot["quarantined"]+=1; o["replaced"]=True
            elif isinstance(stage,dict) and "paid" in stage:
                rr=stage["paid"]; tx=self.tx[o["transaction"]]
                require(rr["transaction_id"]==o["transaction"] and rr["refund_seq"]==tx["last"]
                        and rr["total_minor"]==tx["refunded"],"claim_not_refund")
        # Reputation has no cash or custody effect. Its own review semantics
        # and standard native replay stay with #144; not counted as payment.

    def snapshot(self,case):
        require(case["seed"]==self.seed and case["world_id"]==self.world,"snapshot_scope")
        oid=case["order"]; o=self.orders[oid]; lotid=case["lot"]; lot=self.lots[lotid]
        q=o["quote"]; tx=o["transaction"]; terms=self.tx[tx]["terms"]
        require(tx==case["payment"] and [line["lot_id"] for line in q["items"]]==[lotid],"snapshot_source")
        accounts=[account(terms["payer"]),account(terms["recipient"]),account({"business":terms["service"]})]
        before,after=case["before"],case["after"]
        require(len(before)==len(after)==len(accounts),"missing_wallet")
        # Snapshot from a native single-order isolation route, not a whole-world
        # cash reconciliation across general income and unrelated expenses.
        require(len(self.orders)==len(self.lots)==1,"snapshot_not_isolated")
        for who,x,y in zip(accounts,before,after):
            self.verify(number(y)-number(x)==self.funds[who],"wallet:"+who)
        received=self.goods[lotid,q["buyer"]]
        self.verify(case["received"]==received,"custody:buyer:"+str(q["buyer"]))
        self.verify(case["placed"]==lot["placed"] and case["remaining"]==lot["remaining"]
                    and case["quarantined"]==lot["quarantined"],"custody:lot:"+str(lotid))
        self.verify(case["remaining"]+case["received"]+case["quarantined"]==case["placed"],"missing_unit")
        self.verify(case["available"]+case["reserved"]==case["remaining"],"reservation_inventory")
        self.gaps.discard("no independent closing inventory and wallet observation")

    @staticmethod
    def possession(w):
        def key(i):
            return (i["category"],i["tier"],i["bought_at"],i["valid_days"])
        before,after=w["before_inventory"],w["after_inventory"]
        if len(before)!=w["before_items"] or len(after)!=w["after_items"]: return False
        minute=w["minute"]
        survivors=Counter(key(i) for i in before if i["valid_days"]==0 or i["bought_at"]+1440*i["valid_days"]>minute)
        survivors[(w["category"],"standard",minute,0)]+=1
        return survivors==Counter(map(key,after))

    def mixed(self,series,stock_at):
        require(series["seed"]==self.seed and series["world_id"]==self.world,"mixed_snapshot_scope")
        start=series["from"]; require(series["through"]-start==180*1440,"wrong_duration")
        schedule=[1,15,30,60,90,120,150,179]; ws=series["windows"]
        require([w["day"] for w in ws]==schedule,"missing_observation_window")
        seen=set(); lotid=series["lot"]; lot=self.lots[lotid]; bought=0
        previous=number(series["case_revision"],1)
        for w in ws:
            start_seq,end=number(w["start_seq"],1),number(w["end_seq"],1)
            require(previous<=start_seq<=end<=number(series["final_revision"],1),"window_revision_order")
            previous=end
            require(w["minute"]==start+w["day"]*1440 and w["lot"]==lotid,"window_source")
            before,after=w["before"],w["after"]
            require(len(before)==len(after)==3 and type(w["accepted"]) is bool,"window_schema")
            observed=[number(w["before_stock"]),number(w["after_stock"])]
            expected=[stock_at.get(start_seq),stock_at.get(end)]
            if observed!=expected: self.fault("absolute_stock_at_window",end)
            visible=w["before_units"],w["after_units"]
            for actual, raw in zip(visible, observed):
                if actual is None:
                    if w["accepted"] or w["reason"]!="unavailable": self.fault("stock_visibility",end)
                else:
                    if number(actual)!=raw: self.fault("visible_stock_at_window",end)
            pred=self.store_sales.get(end) if end==start_seq+1 else None
            if w["accepted"]:
                require(end not in seen and pred==(lotid,w["buyer"],w["seller"],w["price"]),"window_sale_source")
                seen.add(end); bought+=1
                delta=[y-x for x,y in zip(before,after)]
                if delta!=[-w["price"],w["price"],0]: self.fault("window_cash",end)
                if not self.possession(w) or observed[0]!=observed[1]+1:
                    self.fault("missing_unit",end)
            else:
                if start_seq!=end or before!=after or w["before_items"]!=w["after_items"] or w["before_units"]!=w["after_units"] or w["before_inventory"]!=w["after_inventory"] or observed[0]!=observed[1]:
                    self.fault("refused_write",end)
        self.verify(seen=={s for s,v in self.store_sales.items() if v[0]==lotid},"unobserved_store_sale")
        self.verify(lot["placed"]==series["placed"] and lot["remaining"]==series["placed"]-bought,"closing_stock")
        self.verify(number(series["closing_stock"])==lot["remaining"],"absolute_closing_stock")
        if not bought: self.gaps.add("no successful later retail window")

    def result(self):
        return {"seed":self.seed,"world_scope":self.world,"rows":self.seq,"bounds_minutes":[self.min_t,self.max_t],
                "counts":dict(self.count),"legacy_modelled_not_receipts":dict(self.legacy),
                "legacy_monthly":[{"seq":seq,"business":b,"reported_revenue_minor":gross,"already_credited_sales_minor":paid,
                 "net_till_adjustment_minor":adjust} for seq,b,gross,paid,adjust in self.monthly],
                "legacy_household_consumption":dict(self.ordinary_purchases),
                "trade_cash_delta_minor":dict(self.funds),"transfer_edges":self.edges,
                "custody":[[lot,buyer,n] for (lot,buyer),n in sorted(self.goods.items())],
                "lots":self.lots,"failures":self.failures,"gaps":sorted(self.gaps),
                "july_accepted":False,"monthly_gate":"blocked: #139 and unified player journey not accepted"}

def inspect(db,case=None,series=None):
    state=Audit(); observed_at=None; state.gaps.add("no independent closing inventory and wallet observation")
    cuts=set()
    if series is not None:
        require(series.get("format")=="r6-tradecheck-2","unbound mixed observation: regenerate with joint.py")
        final_revision=number(series["final_revision"],1)
        through=number(series["through"])
        expected_hash=series["journal_sha256"]
        require(isinstance(expected_hash,str) and len(expected_hash)==64
                and all(x in "0123456789abcdef" for x in expected_hash),"invalid journal fingerprint")
        require(number(series["case_revision"],1)<final_revision,"invalid native cutoff")
        require(len(series["windows"])==8,"missing_observation_window")
        cuts={number(w[field],1) for w in series["windows"] for field in ("start_seq","end_seq")}
        series_lot=number(series["lot"],1)
        fingerprint=hashlib.sha256()
    stock_at={}; last_row=None
    # Paused standalone export only. immutable avoids SQLite creating -wal/-shm
    # in a read-only directory. NEVER ignore an uncheckpointed transaction.
    path=Path(db).resolve()
    for suffix in ("-wal","-journal"):
        side=Path(str(path)+suffix)
        if side.exists() and side.stat().st_size:
            raise ValueError("unsealed save: export with SQLite backup before auditing")
    uri=path.as_uri()+"?mode=ro&immutable=1"
    with sqlite3.connect(uri,uri=True) as con:
        con.execute("PRAGMA query_only=ON"); con.execute("BEGIN")
        if series is not None:
            clock=con.execute("select value from meta where key='now'").fetchone()
            state.verify(clock==(str(through),),"native_clock_mismatch")
        for row in con.execute("select seq,t,kind,subject,payload from events order by seq"):
            if series is not None:
                fingerprint.update(journal_row(row)); last_row=row[0]
            try: state.event(*row)
            except (Fault,ValueError,KeyError,TypeError,IndexError,AttributeError,OverflowError) as e:
                state.fault(str(e),row[0])
            if row[0] in cuts:
                stock_at[row[0]]=state.lots.get(series_lot,{}).get("remaining")
            if series is not None and case is not None and row[0]==series["case_revision"]:
                observed_at=row[0]
                try: state.snapshot(case)
                except (Fault,ValueError,KeyError,TypeError,IndexError) as e: state.fault(str(e))
    if not state.seq: state.fault("empty_world")
    if series is not None:
        state.verify(last_row==final_revision,"final_revision_mismatch")
        state.verify(fingerprint.hexdigest()==expected_hash,"journal_fingerprint_mismatch")
        if observed_at is None: state.fault("missing_native_cutoff")
        try: state.mixed(series,stock_at)
        except (Fault,ValueError,KeyError,TypeError,IndexError) as e: state.fault(str(e))
    elif case is not None:
        try: state.snapshot(case)
        except (Fault,ValueError,KeyError,TypeError,IndexError) as e: state.fault(str(e))
    return state.result()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("db",type=Path); p.add_argument("--observation",type=Path,
        help="paired native CASE145 and REVIEW144 export from the pinned joint runner")
    a=p.parse_args(argv)
    try:
        bundle=unpack(a.observation.read_text()) if a.observation else {}
        r=inspect(a.db,bundle.get("case"),bundle.get("mixed"))
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError) as e:
        print(json.dumps({"input_error":str(e),"july_accepted":False})); return 2
    print(json.dumps(r,ensure_ascii=False,sort_keys=True))
    return 1 if r["failures"] else (0 if r["transfer_edges"] and not r["gaps"] else 2)
if __name__=="__main__": sys.exit(main())
